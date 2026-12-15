"""File-only importer. Spotify is neither imported nor contacted by this module."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict
from pathlib import Path

from .files import Playlist, Track, atomic_write, load_playlist, now
from .matching import ALGORITHM, MATCH_POLICY, classify_candidates, match
from .store import Store
from .google_api import ConnectionIssue, PlaylistConflict, RequestRejected


class Importer:
    def __init__(self, store: Store, youtube, progress=lambda event: None, cancelled=lambda: False):
        self.store, self.youtube, self.progress, self.cancelled = store, youtube, progress, cancelled

    def job(self, identity):
        value = self.store.get("imports", identity)
        if not value:
            raise ValueError("Importação não encontrada.")
        return value

    def rows(self, identity):
        return self.store.values("tracks:" + identity)

    def update(self, job, **changes):
        job.update(changes | {"updated_at": now()})
        self.store.put("imports", job["id"], job)
        self.progress(self.report(job["id"]))

    def _reclassify(self, job):
        if job.get("match_policy") == MATCH_POLICY or job.get("playlist_id") or job["stage"] in ("creating", "complete"):
            return
        entries = []
        for row in self.rows(job["id"]):
            if row.get("decision") in ("manual", "skip") or row["status"] == "error":
                continue
            for item in row["candidates"]:
                item["reasons"] = [reason.replace("; exige revisão", "") for reason in item.get("reasons", [])]
            row.update(classify_candidates(row["candidates"]))
            entries.append((f"{row['track']['position']:09d}", row))
        self.store.put_many("tracks:" + job["id"], entries)
        self.update(job, match_policy=MATCH_POLICY)

    def reclassify(self, identity):
        """Reapply acceptance rules to saved results without searching or writing remotely."""
        with self.store.lock(identity):
            self._reclassify(self.job(identity))
            return self.report(identity)

    def prepare(self, path: Path, limit: int | None = None):
        playlist = load_playlist(path)
        if limit is not None and limit < 1:
            raise ValueError("Amostra deve conter pelo menos 1 faixa.")
        tracks = playlist.tracks[:limit] if limit else playlist.tracks
        identity = hashlib.sha256(f"{playlist.fingerprint()}:{limit}:{ALGORITHM}".encode()).hexdigest()[:24]
        with self.store.lock(identity):
            job = self.store.get("imports", identity)
            if job is None:
                source_path = self.store.directory / "sources" / f"{identity}.json"
                atomic_write(source_path, json.dumps(playlist.to_dict(), ensure_ascii=False))
                job = {"id": identity, "name": playlist.name, "total": len(tracks), "source_total": len(playlist.tracks),
                       "source": str(source_path.resolve()), "fingerprint": playlist.fingerprint(), "created_at": now(),
                       "stage": "searching", "playlist_id": None, "added": 0, "pending_batch": None,
                       "marker": f"[musicalot:{identity}]", "match_policy": MATCH_POLICY}
                self.store.put("imports", identity, job)
            if job.get("playlist_id") or job["stage"] == "creating":
                return self.report(identity)
            self._reclassify(job)
            self.update(job, stage="searching", error=None)
            for track in tracks:
                if self.cancelled():
                    self.update(job, stage="paused")
                    return self.report(identity)
                key = f"{track.position:09d}"
                existing = self.store.get("tracks:" + identity, key)
                if existing and (existing.get("decision") or existing["status"] != "error"):
                    continue
                try:
                    result = match(track, self.youtube.search(track))
                except Exception as exc:
                    result = {"status": "error", "confidence": 0, "candidates": [], "decision": None,
                              "selected_video_id": None, "error": type(exc).__name__}
                self.store.put("tracks:" + identity, key, {"track": asdict(track)} | result)
                self.progress(self.report(identity))
            self.update(job, stage="review")
            return self.report(identity)

    def review(self, identity, position, video_id=None, skip=False):
        with self.store.lock(identity):
            job = self.job(identity)
            if job.get("playlist_id") or job["stage"] == "creating":
                raise ValueError("As decisões ficam bloqueadas após iniciar a criação da playlist.")
            key = f"{position:09d}"
            row = self.store.get("tracks:" + identity, key)
            if not row:
                raise ValueError("Posição não encontrada.")
            if skip:
                row.update(decision="skip", selected_video_id=None)
            else:
                if video_id not in [c["video_id"] for c in row["candidates"]]:
                    raise ValueError("Selecione um dos candidatos pesquisados para essa faixa.")
                row.update(decision="manual", selected_video_id=video_id)
            self.store.put("tracks:" + identity, key, row)
            return self.report(identity)

    def report(self, identity, detailed=False):
        job = self.job(identity)
        counts = {"found": 0, "doubtful": 0, "not_found": 0, "errors": 0, "skipped": 0, "resolved": 0}
        searched = 0
        for status, decision, count in self.store.counts("tracks:" + identity):
            counts["errors" if status == "error" else status] += count
            counts["skipped"] += count if decision == "skip" else 0
            counts["resolved"] += count if decision in ("automatic", "manual", "skip") else 0
            searched += count
        result = job | counts | {"searched": searched, "pending": job["total"] - counts["resolved"],
                                "playlist_url": f"https://music.youtube.com/playlist?list={job['playlist_id']}" if job.get("playlist_id") else None}
        if detailed:
            result["tracks"] = self.rows(identity)
        return result

    def save_report(self, identity):
        report = self.report(identity, detailed=True)
        path = self.store.directory / "reports" / f"{identity}.json"
        atomic_write(path, json.dumps(report, ensure_ascii=False, indent=2))
        return path

    def _recover_creation(self, job):
        matches = []
        for entry in self.youtube.library():
            identity = entry.get("playlistId")
            if not identity or entry.get("title") != job["name"]:
                continue
            playlist = self.youtube.playlist(identity)
            if job["marker"] in playlist.get("description", ""):
                matches.append(identity)
        if len(matches) != 1:
            raise ValueError("Criação anterior sem confirmação. Não criaremos outra playlist. Use attach com o ID da playlist que contém o marcador da operação, ou verifique sua biblioteca.")
        self.update(job, playlist_id=matches[0], stage="adding")

    def attach(self, identity, playlist_id):
        with self.store.lock(identity):
            job = self.job(identity)
            if job["stage"] != "creating" or job.get("playlist_id"):
                raise ValueError("attach só recupera uma criação pendente sem ID.")
            remote = self.youtube.playlist(playlist_id)
            if job["marker"] not in remote.get("description", ""):
                raise ValueError("Playlist não contém o marcador desta operação.")
            self.update(job, playlist_id=playlist_id, stage="adding")

    def _add_batch(self, job, batch, videos):
        import time
        for attempt in range(4):
            if self.cancelled():
                # No request was sent on this iteration. Leave reconciliation to resume.
                raise RequestRejected("import_paused", "Importação pausada; o progresso foi preservado.")
            try:
                if getattr(self.youtube, "explicit_positions", False):
                    self.youtube.add(job["playlist_id"], batch, position=job["added"])
                else:
                    self.youtube.add(job["playlist_id"], batch)
                return
            except PlaylistConflict as exc:
                self.update(job, last_conflict={"code": exc.code, "destination_position": job["added"] + 1,
                                               "attempt": attempt + 1, "at": now()})
                # A 409 can refer to a concurrent update or an already present video.
                # Neither status alone proves this source occurrence was added.
                remote = self.youtube.playlist(job["playlist_id"])
                if job["marker"] not in remote.get("description", ""):
                    raise ConnectionIssue("playlist_marker_changed", "O marcador da playlist mudou. A importação foi interrompida para conferir o destino.") from None
                actual = [item.get("videoId") for item in remote.get("tracks", [])]
                before = videos[:job["added"]]
                if actual == before + batch:
                    return  # This exact occurrence is already confirmed, including its position.
                if actual != before:
                    raise ConnectionIssue("playlist_sequence_changed", "O conteúdo remoto divergiu durante o conflito. A adição permanece pendente de conferência; nenhuma faixa será repetida automaticamente.") from None
                if exc.code == "video_already_in_playlist" or attempt == 3:
                    raise
                time.sleep(2 ** attempt)

    def apply(self, identity, confirmed=False, retry_uncertain=False):
        if not confirmed:
            raise ValueError("Criação/alteração requer confirmação explícita (--confirm).")
        with self.store.lock(identity):
            job = self.job(identity)
            rows = self.rows(identity)
            if len(rows) != job["total"] or any(r.get("decision") not in ("automatic", "manual", "skip") for r in rows):
                raise ValueError("Revise ou pule explicitamente todas as faixas pendentes antes de importar.")
            videos = [r["selected_video_id"] for r in rows if r["decision"] != "skip"]
            if not videos:
                raise ValueError("Nenhuma faixa aprovada para adicionar.")
            if job["stage"] == "complete":
                return self.report(identity)
            if self.cancelled():
                self.update(job, stage="paused")
                return self.report(identity)
            if job["stage"] == "creating" and not job.get("playlist_id"):
                self._recover_creation(job)
            if not job.get("playlist_id"):
                self.update(job, stage="creating")  # Commit BEFORE the irreversible request.
                try:
                    playlist_id = self.youtube.create(job["name"], "Importada de arquivo local. " + job["marker"])
                except RequestRejected as exc:
                    self.update(job, stage="paused", error=str(exc), error_code=exc.code)
                    self.save_report(identity)
                    return self.report(identity)
                if not isinstance(playlist_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", playlist_id):
                    raise ValueError("Criação sem ID confirmado; será reconciliada antes de nova tentativa.")
                self.update(job, playlist_id=playlist_id, stage="adding")
            remote = self.youtube.playlist(job["playlist_id"])
            if job["marker"] not in remote.get("description", ""):
                raise ValueError("Marcador da playlist mudou; operação interrompida para evitar alterações indevidas.")
            actual = [t.get("videoId") for t in remote.get("tracks", [])]
            added, pending = job["added"], job.get("pending_batch")
            if pending:
                expected_after = videos[:added] + pending
                if actual == expected_after:
                    self.update(job, added=len(expected_after), pending_batch=None, stage="adding")
                elif actual == videos[:added] and retry_uncertain:
                    self.update(job, pending_batch=None, stage="adding")
                else:
                    raise ValueError("Adição anterior incerta ou parcial. Nenhum lote será repetido automaticamente. Verifique a playlist; --retry-uncertain permite repetir somente se o prefixo confirmado estiver intacto.")
            elif actual != videos[:added]:
                raise ValueError("Conteúdo remoto diverge do progresso salvo; importação interrompida sem adicionar duplicatas.")
            self.update(job, stage="adding", error=None, error_code=None)
            while job["added"] < len(videos):
                if self.cancelled():
                    self.update(job, stage="paused")
                    self.save_report(identity)
                    return self.report(identity)
                batch = videos[job["added"]:job["added"] + getattr(self.youtube, "batch_size", 25)]
                self.update(job, pending_batch=batch, stage="adding")
                try:
                    self._add_batch(job, batch, videos)
                except RequestRejected as exc:
                    self.update(job, stage="paused", pending_batch=None, error=str(exc), error_code=exc.code)
                    self.save_report(identity)
                    return self.report(identity)
                except Exception:
                    self.update(job, stage="uncertain", error="Adição sem confirmação. Retome para reconciliar com a playlist remota.")
                    self.save_report(identity)
                    raise
                self.update(job, added=job["added"] + len(batch), pending_batch=None)
            # Verify the final exact sequence, including intentional duplicate occurrences.
            remote = self.youtube.playlist(job["playlist_id"])
            if [t.get("videoId") for t in remote.get("tracks", [])] != videos:
                self.update(job, stage="uncertain", error="Verificação final remota não confirmou ordem/quantidade.")
                raise ValueError("Verificação final divergiu; playlist não marcada como concluída.")
            self.update(job, stage="complete", error=None, error_code=None)
            self.save_report(identity)
            return self.report(identity)
