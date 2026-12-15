"""Spotify-only extraction. No YouTube code or authentication is used here."""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .files import Playlist, Track, atomic_write, now, save_playlist


def playlist_id(value: str) -> str:
    parsed = urlparse(value.strip())
    match = re.fullmatch(r"/(?:intl-[a-z]{2}/)?playlist/([A-Za-z0-9]{22})/?", parsed.path)
    if parsed.scheme != "https" or parsed.netloc != "open.spotify.com" or not match or parsed.username:
        raise ValueError("Use https://open.spotify.com/playlist/ seguido do ID de 22 caracteres.")
    return match[1]


class ProgressTransport:
    """Observe successful playlist pages without recording auth headers or tokens."""
    def __init__(self, inner, callback):
        self.inner, self.callback = inner, callback
        self.pages = {}
        self.total = None
        self.revisions = set()
        self.first_url = None
        self.first_headers = None

    def get(self, url, *, headers=None):
        response = self.inner.get(url, headers=headers)
        if urlparse(url).hostname == "api-partner.spotify.com" and response.status_code == 200:
            try:
                union = response.json().get("data", {}).get("playlistV2", {})
                content = union.get("content", {})
                if "items" in content:
                    variables = json.loads(parse_qs(urlparse(url).query).get("variables", ["{}"])[0])
                    offset = int(variables.get("offset", 0))
                    self.pages[offset] = len(content["items"])
                    self.total = content.get("totalCount", self.total)
                    if union.get("revisionId"):
                        self.revisions.add(union["revisionId"])
                    if offset == 0:
                        self.first_url, self.first_headers = url, headers
                    self.callback({"stage": "extracting", "extracted": sum(self.pages.values()), "total": self.total})
            except (ValueError, TypeError, AttributeError):
                pass  # Progress parsing never changes the library's extraction semantics.
        return response

    def close(self):
        self.inner.close()


def export_playlist(url: str, output: Path, data_dir: Path, progress=lambda event: None) -> dict:
    from spotify_scraper import SpotifyClient, CacheConfig, FileCache, RateLimit, RetryPolicy
    from spotify_scraper.http import CachingTransport, HttpxTransport

    identity = playlist_id(url)
    checkpoint = data_dir / "extractions" / f"{identity}.json"

    def update(event):
        atomic_write(checkpoint, json.dumps(event | {"playlist_id": identity, "updated_at": now()}))
        progress(event)

    update({"stage": "starting", "extracted": 0, "total": None})
    # Cache only credential-free pathfinder responses. Resume reuses successful pages.
    transport = HttpxTransport(
        rate_limit=RateLimit(per_second=2, burst=1),
        host_rate_limits={"api-partner.spotify.com": RateLimit(per_second=2, burst=1)},
        retry=RetryPolicy(max_attempts=5, backoff_base=1, backoff_max=60), timeout=30,
    )
    cache_store = FileCache(data_dir / "spotify-cache")
    cached = CachingTransport(transport, CacheConfig(store=cache_store, ttl_seconds=3600))
    observer = ProgressTransport(cached, update)
    try:
        with SpotifyClient(transport=observer) as client:
            source = client.get_playlist(identity, max_tracks=None)
            if not observer.first_url or not observer.revisions:
                raise ValueError("Apenas dados de embed foram recuperados; completude não comprovada. Execute novamente mais tarde.")
            if len(observer.revisions) > 1:
                cache_store.clear()
                raise ValueError("A playlist mudou entre páginas; cache invalidado. Execute novamente.")
            # Fetch the initial page without cache to detect edits since a checkpoint.
            if observer.first_url:
                fresh = transport.get(observer.first_url, headers=observer.first_headers).json().get("data", {}).get("playlistV2", {})
                if not fresh.get("revisionId") or fresh["revisionId"] not in observer.revisions:
                    cache_store.clear()
                    raise ValueError("Revisão da playlist mudou ou não pôde ser confirmada. Execute novamente.")
        if source.total_tracks is None:
            raise ValueError("Spotify não informou o total; não é possível comprovar completude.")
        if len(source.tracks) != source.total_tracks:
            raise ValueError(
                f"Extração incompleta: {len(source.tracks)} de {source.total_tracks}. "
                "Páginas recuperadas estão em cache; execute novamente. "
                "Itens removidos/episódios podem não ser fornecidos pelo extrator."
            )
        offset = 0
        for page_offset, count in sorted(observer.pages.items()):
            if page_offset != offset:
                raise ValueError("Paginação contém lacunas; arquivo completo não será publicado.")
            offset += count
        if offset != source.total_tracks or observer.total != source.total_tracks:
            raise ValueError("Total das páginas difere dos metadados; arquivo completo não será publicado.")
        tracks = []
        for index, entry in enumerate(source.tracks, 1):
            item = entry.track
            tracks.append(Track(
                position=index, title=item.name, artists=[a.name for a in item.artists],
                album=item.album.name if item.album else None, duration_ms=item.duration_ms,
                spotify_id=item.id, url=item.url, isrc=getattr(item, "isrc", None), available=item.playable,
            ))
        playlist = Playlist(
            name=source.name, description=source.description,
            owner=source.owner.name if source.owner else None, url=source.url,
            spotify_id=identity, total_tracks=source.total_tracks, tracks=tracks,
        )
        paths = save_playlist(playlist, output)
        result = {"stage": "complete", "extracted": len(tracks), "total": source.total_tracks,
                  "name": source.name, "csv": str(paths[0]), "json": str(paths[1]),
                  "fingerprint": playlist.fingerprint()}
        update(result)
        return result
    except Exception:
        update({"stage": "failed", "extracted": sum(observer.pages.values()), "total": observer.total,
                "message": "Extração não concluída. Nenhum arquivo parcial foi publicado como completo."})
        raise
