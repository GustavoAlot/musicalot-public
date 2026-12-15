"""Versioned, platform-neutral interchange files; no platform dependencies."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


@dataclass
class Track:
    position: int
    title: str
    artists: list[str]
    album: str | None = None
    duration_ms: int | None = None
    spotify_id: str | None = None
    url: str | None = None
    isrc: str | None = None
    available: bool = True

    def __post_init__(self):
        if type(self.position) is not int or self.position < 1:
            raise ValueError("Posição deve ser um inteiro positivo.")
        if not isinstance(self.title, str) or not self.title.strip():
            raise ValueError(f"Título vazio na posição {self.position}.")
        if not isinstance(self.artists, list) or not self.artists or any(
            not isinstance(a, str) or not a.strip() for a in self.artists
        ):
            raise ValueError(f"Artistas inválidos na posição {self.position}.")
        if self.duration_ms is not None and (type(self.duration_ms) is not int or self.duration_ms < 0):
            raise ValueError("Duração deve ser um inteiro não negativo.")
        if type(self.available) is not bool:
            raise ValueError("Campo available deve ser booleano.")
        for key in ("album", "spotify_id", "url", "isrc"):
            if getattr(self, key) is not None and not isinstance(getattr(self, key), str):
                raise ValueError(f"Campo {key} deve ser texto ou null.")


@dataclass
class Playlist:
    name: str
    tracks: list[Track]
    description: str = ""
    owner: str | None = None
    url: str | None = None
    spotify_id: str | None = None
    total_tracks: int | None = None
    exported_at: str = field(default_factory=now)
    complete: bool = True
    schema_version: int = 1

    def validate(self) -> None:
        if self.schema_version != 1:
            raise ValueError("Versão de arquivo não suportada.")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Nome da playlist é obrigatório.")
        if self.complete is not True:
            raise ValueError("Arquivo marcado como incompleto; importação recusada.")
        if self.total_tracks is not None and (type(self.total_tracks) is not int or self.total_tracks != len(self.tracks)):
            raise ValueError(f"Extração incompleta: {len(self.tracks)} de {self.total_tracks} faixas.")
        if [t.position for t in self.tracks] != list(range(1, len(self.tracks) + 1)):
            raise ValueError("Posições devem ser contíguas, em ordem, começando por 1.")

    def to_dict(self) -> dict:
        self.validate()
        return asdict(self)

    def fingerprint(self) -> str:
        # Export timestamp and file format do not change import identity.
        value = {"name": self.name, "tracks": [asdict(t) for t in self.tracks]}
        return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


FIELDS = list(Track.__dataclass_fields__)
META_FIELDS = [k for k in Playlist.__dataclass_fields__ if k != "tracks"]


def save_playlist(playlist: Playlist, base: Path) -> tuple[Path, Path]:
    data = playlist.to_dict()
    json_path, csv_path = base.with_suffix(".json"), base.with_suffix(".csv")
    atomic_write(json_path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    # Repeat metadata so the CSV is independently importable and has an ordinary header.
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=FIELDS + ["playlist_" + k for k in META_FIELDS])
    writer.writeheader()
    metadata = {"playlist_" + k: json.dumps(data[k], ensure_ascii=False) for k in META_FIELDS}
    for track in playlist.tracks:
        row = asdict(track)
        row["artists"] = json.dumps(track.artists, ensure_ascii=False)
        row["available"] = json.dumps(track.available)
        writer.writerow(row | metadata)
    atomic_write(csv_path, "\ufeff" + output.getvalue())
    # Empty playlists have no metadata rows; companion JSON remains authoritative.
    return csv_path, json_path


def load_playlist(path: Path) -> Playlist:
    if path.stat().st_size > 100_000_000:
        raise ValueError("Arquivo excede 100 MB de proteção de memória local.")
    if path.suffix.lower() == ".json":
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict) or not isinstance(data.get("tracks"), list):
            raise ValueError("JSON deve conter um objeto com a lista tracks.")
        data = dict(data)
        data["tracks"] = [Track(**t) for t in data["tracks"]]
        playlist = Playlist(**data)
    elif path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if not {"title", "artists"}.issubset(reader.fieldnames or []):
                raise ValueError("CSV exige colunas title e artists (artistas em JSON ou separados por ;).")
            tracks, metadata = [], None
            for position, row in enumerate(reader, 1):
                current = {k: json.loads(row["playlist_" + k]) for k in META_FIELDS if row.get("playlist_" + k)}
                if metadata is None:
                    metadata = current
                elif current != metadata:
                    raise ValueError("Metadados inconsistentes entre linhas CSV.")
                artists = row["artists"].strip()
                tracks.append(Track(
                    position=int(row.get("position") or position), title=row["title"],
                    artists=json.loads(artists) if artists.startswith("[") else [a.strip() for a in artists.split(";")],
                    album=row.get("album") or None,
                    duration_ms=int(row["duration_ms"]) if row.get("duration_ms") else None,
                    spotify_id=row.get("spotify_id") or None, url=row.get("url") or None,
                    isrc=row.get("isrc") or None, available=json.loads(row.get("available") or "true"),
                ))
        playlist = Playlist(**({"name": path.stem} | (metadata or {})), tracks=tracks)
    else:
        raise ValueError("Selecione um arquivo .csv ou .json.")
    playlist.validate()
    return playlist
