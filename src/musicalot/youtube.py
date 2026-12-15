"""YouTube Music adapter. Reads retry; mutations are deliberately never retried here."""
from __future__ import annotations

import hashlib
import json
import random
import threading
import time
from pathlib import Path

import requests

from .store import Store


class TimeoutSession(requests.Session):
    def request(self, method, url, **kwargs):
        kwargs.setdefault("timeout", 30)
        return super().request(method, url, **kwargs)


def oauth_credentials(client_path: Path | None = None):
    from ytmusicapi import OAuthCredentials
    from .credentials import client_config
    config = client_config(client_path)
    if not config:
        raise ValueError("Configure a conexão Google na interface ou as variáveis OAuth locais. Consulte README.md.")
    return OAuthCredentials(config["client_id"], config["client_secret"], session=TimeoutSession())


class YouTube:
    batch_size = 1
    explicit_positions = True
    provider_name = "youtube_data_api"

    def __init__(self, store: Store, auth: Path | None = None):
        from ytmusicapi import YTMusic
        self.store = store
        self._session = TimeoutSession()
        self.client = YTMusic(requests_session=self._session)
        from .official_youtube import OfficialYouTube
        self.official = OfficialYouTube(auth, self._session, token_store=getattr(store, "token_store", None),
                                       config=getattr(store, "oauth_config", None)) if auth else None
        self._lock = threading.Lock()
        self._last = 0.0

    def _call(self, method, *args, write=False, **kwargs):
        with self._lock:
            for attempt in range(5):
                time.sleep(max(0, 0.6 - (time.monotonic() - self._last)))
                self._last = time.monotonic()
                try:
                    return getattr(self.client, method)(*args, **kwargs)
                except Exception as exc:
                    # The session itself does not retry POSTs. Read-only YT operations use POST too.
                    response = getattr(exc, "response", None)
                    code = getattr(response, "status_code", None)
                    retryable = isinstance(exc, (requests.Timeout, requests.ConnectionError)) or code in (429, 500, 502, 503, 504)
                    # ytmusicapi embeds HTTP status in a sanitized server exception.
                    if type(exc).__name__ == "YTMusicServerError":
                        retryable = any(f"{c}" in str(exc) for c in (429, 500, 502, 503, 504))
                    if write or not retryable or attempt == 4:
                        raise
                    try:
                        retry_after = float(response.headers.get("Retry-After", "0")) if response is not None else 0
                    except ValueError:
                        retry_after = 0
                    if retry_after > 120:
                        raise
                    time.sleep(max(retry_after, min(30, 2 ** attempt) + random.random()))

    def search(self, track):
        queries = [" ".join([track.title, *track.artists])]
        if track.isrc:
            queries.insert(0, track.isrc)
        results = []
        for query in queries:
            key = hashlib.sha256(("en:songs:" + query).encode()).hexdigest()
            cached = self.store.get("search", key, ttl=7 * 86400)
            if cached is None:
                cached = self._call("search", query, filter="songs", limit=20, ignore_spelling=True)
                self.store.put("search", key, cached)
            results.extend(cached)
        return results

    def create(self, title, description):
        return self._destination().create(title, description)

    def add(self, playlist_id, videos, position=None):
        return self._destination().add(playlist_id, videos, position)

    def playlist(self, playlist_id):
        return self._destination().playlist(playlist_id)

    def library(self):
        return self._destination().library()

    def account(self):
        return self._destination().account()

    def _destination(self):
        if self.official is None:
            raise ValueError("Conecte sua conta Google antes de acessar a playlist de destino.")
        return self.official
