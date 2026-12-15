"""Small durable SQLite store and cross-process operation locks."""
from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path


class Store:
    def __init__(self, directory: Path):
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "musicalot.sqlite3"
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE IF NOT EXISTS records (bucket TEXT, key TEXT, value TEXT NOT NULL, updated REAL NOT NULL, PRIMARY KEY(bucket,key))")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        try:
            with db:
                yield db
        finally:
            db.close()

    def get(self, bucket, key, ttl=None):
        with self.connect() as db:
            row = db.execute("SELECT value, updated FROM records WHERE bucket=? AND key=?", (bucket, str(key))).fetchone()
        return json.loads(row[0]) if row and (ttl is None or time.time() - row[1] < ttl) else None

    def put(self, bucket, key, value):
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO records VALUES (?,?,?,?)", (bucket, str(key), json.dumps(value, ensure_ascii=False), time.time()))

    def put_many(self, bucket, entries):
        updated = time.time()
        with self.connect() as db:
            db.executemany("INSERT OR REPLACE INTO records VALUES (?,?,?,?)", [
                (bucket, str(key), json.dumps(value, ensure_ascii=False), updated) for key, value in entries
            ])

    def values(self, bucket):
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.execute("SELECT value FROM records WHERE bucket=? ORDER BY key", (bucket,))]

    def counts(self, bucket):
        with self.connect() as db:
            return db.execute(
                "SELECT json_extract(value,'$.status'), json_extract(value,'$.decision'), COUNT(*) "
                "FROM records WHERE bucket=? GROUP BY 1,2", (bucket,)
            ).fetchall()

    @contextmanager
    def lock(self, identity: str):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", identity):
            raise ValueError("Identificador de operação inválido.")
        # The OS releases this lock even if the process crashes. Never remove lock files.
        path = self.directory / ("lock-" + identity + ".lck")
        with path.open("a+b") as handle:
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise ValueError("Esta operação já está em execução em outro processo.") from exc
            try:
                yield
            finally:
                handle.seek(0)
                if os.name == "nt":
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
