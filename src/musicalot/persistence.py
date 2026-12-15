"""Tenant-scoped durable records, encrypted OAuth tokens and recoverable files."""
from __future__ import annotations

import gzip
import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from cryptography.fernet import Fernet

from .files import atomic_write
from .store import Store


class Repository:
    """PostgreSQL in deployment; an explicitly injected SQLite backend in tests."""
    def __init__(self, encryption_key, *, database_url=None, test_sqlite=None):
        self.cipher = Fernet(encryption_key.encode())
        self.sqlite = Path(test_sqlite) if test_sqlite is not None else None
        self.pool = self.owner = None
        if self.sqlite is None:
            from psycopg_pool import ConnectionPool
            self.pool = ConnectionPool(database_url, min_size=1, max_size=4, timeout=10,
                kwargs={'connect_timeout':10, 'sslmode':'verify-full', 'sslrootcert':'system', 'prepare_threshold':None}, open=True)
            self.pool.wait(timeout=15)
        else:
            self.sqlite.parent.mkdir(parents=True, exist_ok=True)
        self.database_url = database_url
        self._initialize()

    def table(self, name):
        return 'musicalot_'+name if self.sqlite is not None else 'musicalot.'+name

    @contextmanager
    def connection(self):
        if self.sqlite is not None:
            db = sqlite3.connect(self.sqlite, timeout=20)
            try:
                with db:
                    yield db
            finally:
                db.close()
        else:
            with self.pool.connection() as db:
                with db.transaction():
                    yield db

    def execute(self, db, sql, parameters=()):
        return db.execute(sql.replace('?', '%s') if self.sqlite is None else sql, parameters)

    def _initialize(self):
        json_type = 'TEXT' if self.sqlite is not None else 'JSONB'
        blob_type = 'BLOB' if self.sqlite is not None else 'BYTEA'
        with self.connection() as db:
            if self.sqlite is None:
                db.execute('CREATE SCHEMA IF NOT EXISTS musicalot')
                db.execute('REVOKE ALL ON SCHEMA musicalot FROM PUBLIC')
            definitions = {
                'records':f'namespace TEXT, bucket TEXT, key TEXT, value {json_type} NOT NULL, updated DOUBLE PRECISION NOT NULL, PRIMARY KEY(namespace,bucket,key)',
                'tokens':f'namespace TEXT PRIMARY KEY, value {blob_type} NOT NULL',
                'artifacts':f'namespace TEXT, path TEXT, value {blob_type} NOT NULL, PRIMARY KEY(namespace,path)',
                'sessions':'id TEXT PRIMARY KEY, csrf TEXT NOT NULL, uid TEXT, expires DOUBLE PRECISION NOT NULL',
                'flows':'session_id TEXT PRIMARY KEY, state TEXT NOT NULL, verifier TEXT NOT NULL, expires DOUBLE PRECISION NOT NULL',
            }
            for name, definition in definitions.items():
                db.execute(f'CREATE TABLE IF NOT EXISTS {self.table(name)} ({definition})')

    def acquire_runtime(self):
        if self.sqlite is None:
            import psycopg
            self.owner = psycopg.connect(self.database_url, autocommit=True, connect_timeout=10,
                sslmode='verify-full', sslrootcert='system', prepare_threshold=None)
            if not self.owner.execute('SELECT pg_try_advisory_lock(762815097)').fetchone()[0]:
                self.owner.close()
                self.owner = None
                raise ValueError('Já existe um processo de produção ativo. Use uma instância e um worker.')

    def assert_owner(self):
        if self.sqlite is None:
            if self.owner is None or self.owner.closed:
                raise ValueError('A conexão de coordenação foi perdida. A operação deve ser retomada após reiniciar.')
            self.owner.execute('SELECT 1')

    def close(self):
        if self.owner is not None:
            self.owner.close()
        if self.pool is not None:
            self.pool.close()

    def put(self, namespace, bucket, key, value):
        encoded = json.dumps(value, ensure_ascii=False)
        cast = '?' if self.sqlite is not None else 'CAST(? AS JSONB)'
        with self.connection() as db:
            self.execute(db, f'INSERT INTO {self.table("records")} VALUES (?,?,?,{cast},?) ON CONFLICT(namespace,bucket,key) DO UPDATE SET value=excluded.value,updated=excluded.updated',
                         (namespace,bucket,str(key),encoded,time.time()))

    def get(self, namespace, bucket, key, ttl=None):
        with self.connection() as db:
            row = self.execute(db, f'SELECT value,updated FROM {self.table("records")} WHERE namespace=? AND bucket=? AND key=?', (namespace,bucket,str(key))).fetchone()
        if row is None or ttl is not None and time.time()-row[1] >= ttl:
            return None
        return json.loads(row[0]) if isinstance(row[0], str) else row[0]

    def values(self, namespace, bucket):
        with self.connection() as db:
            rows = self.execute(db, f'SELECT value FROM {self.table("records")} WHERE namespace=? AND bucket=? ORDER BY key', (namespace,bucket)).fetchall()
        return [json.loads(row[0]) if isinstance(row[0],str) else row[0] for row in rows]

    def counts(self, namespace, bucket):
        with self.connection() as db:
            return self.execute(db, f"SELECT value->>'status',value->>'decision',COUNT(*) FROM {self.table('records')} WHERE namespace=? AND bucket=? GROUP BY 1,2", (namespace,bucket)).fetchall()

    def artifact(self, namespace, path, content=None):
        with self.connection() as db:
            if content is not None:
                self.execute(db, f'INSERT INTO {self.table("artifacts")} VALUES (?,?,?) ON CONFLICT(namespace,path) DO UPDATE SET value=excluded.value',
                             (namespace,path,gzip.compress(content)))
                return
            row = self.execute(db, f'SELECT value FROM {self.table("artifacts")} WHERE namespace=? AND path=?', (namespace,path)).fetchone()
        if row is None:
            raise ValueError('Arquivo não encontrado no armazenamento desta conta.')
        return gzip.decompress(bytes(row[0]))

    def token(self, namespace, value=None):
        with self.connection() as db:
            if value is not None:
                encrypted = self.cipher.encrypt(json.dumps(value).encode())
                self.execute(db, f'INSERT INTO {self.table("tokens")} VALUES (?,?) ON CONFLICT(namespace) DO UPDATE SET value=excluded.value', (namespace,encrypted))
                return
            row = self.execute(db, f'SELECT value FROM {self.table("tokens")} WHERE namespace=?', (namespace,)).fetchone()
        return json.loads(self.cipher.decrypt(bytes(row[0]))) if row else None

    def new_session(self, identity, csrf, uid, expires):
        with self.connection() as db:
            self.execute(db, f'INSERT INTO {self.table("sessions")} VALUES (?,?,?,?)', (identity,csrf,uid,expires))

    def session(self, identity):
        with self.connection() as db:
            row = self.execute(db, f'SELECT csrf,uid,expires FROM {self.table("sessions")} WHERE id=? AND expires>?', (identity,time.time())).fetchone()
        return {'id':identity,'csrf':row[0],'uid':row[1]} if row else None

    def remove_session(self, identity):
        with self.connection() as db:
            self.execute(db, f'DELETE FROM {self.table("sessions")} WHERE id=?', (identity,))
            self.execute(db, f'DELETE FROM {self.table("flows")} WHERE session_id=?', (identity,))

    def demote_session(self, identity):
        with self.connection() as db:
            self.execute(db, f'UPDATE {self.table("sessions")} SET uid=NULL,expires=? WHERE id=?', (time.time()+900,identity))

    def flow(self, identity, state=None, verifier=None):
        with self.connection() as db:
            if verifier is not None:
                self.execute(db, f'INSERT INTO {self.table("flows")} VALUES (?,?,?,?) ON CONFLICT(session_id) DO UPDATE SET state=excluded.state,verifier=excluded.verifier,expires=excluded.expires', (identity,state,verifier,time.time()+600))
                return
            row = self.execute(db, f"UPDATE {self.table('flows')} SET state='consumed:' || state WHERE session_id=? AND state=? AND expires>? RETURNING verifier", (identity,state,time.time())).fetchone()
        return row[0] if row else None

    def finish_flow(self, identity, state):
        with self.connection() as db:
            return self.execute(db, f'DELETE FROM {self.table("flows")} WHERE session_id=? AND state=? AND expires>? RETURNING session_id', (identity,'consumed:'+state,time.time())).fetchone() is not None

    def pending_flow(self, identity):
        with self.connection() as db:
            row = self.execute(db, f'SELECT state,verifier FROM {self.table("flows")} WHERE session_id=? AND expires>?', (identity,time.time())).fetchone()
        return row

    def cancel_flow(self, identity):
        with self.connection() as db:
            self.execute(db, f'DELETE FROM {self.table("flows")} WHERE session_id=?', (identity,))

    def delete_user(self, namespace):
        with self.connection() as db:
            for table in ('records','tokens','artifacts'):
                self.execute(db, f'DELETE FROM {self.table(table)} WHERE namespace=?', (namespace,))
            self.execute(db, f'DELETE FROM {self.table("sessions")} WHERE uid=?', (namespace,))

    def cleanup_sessions(self):
        with self.connection() as db:
            for table in ('sessions','flows'):
                self.execute(db, f'DELETE FROM {self.table(table)} WHERE expires<?', (time.time(),))


class TokenVault:
    def __init__(self, repository, uid):
        self.repository, self.uid = repository, uid

    def load(self):
        return self.repository.token(self.uid)

    def save(self, value):
        self.repository.token(self.uid, value)

    def exists(self):
        return self.load() is not None

    def assert_owner(self):
        self.repository.assert_owner()


class PersistentStore(Store):
    def __init__(self, repository, uid, directory, oauth_config):
        self.repository, self.uid = repository, uid
        self.directory = Path(directory).resolve()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.oauth_config = oauth_config
        self.token_store = TokenVault(repository,uid)
        self._files, self._file_lock = {}, threading.RLock()

    def _encode(self, value):
        if isinstance(value, dict):
            return {key:self._encode(item) for key,item in value.items()}
        if isinstance(value, list):
            return [self._encode(item) for item in value]
        if isinstance(value, str):
            try:
                path = Path(value)
                if path.is_absolute():
                    path = path.resolve()
                if path.is_absolute() and path.is_relative_to(self.directory) and path.is_file():
                    relative = path.relative_to(self.directory).as_posix()
                    with self._file_lock:
                        stamp = (path.stat().st_mtime_ns,path.stat().st_size)
                        if stamp != self._files.get(relative):
                            if stamp[1] > 25_000_000:
                                raise ValueError('Arquivo excede o limite de armazenamento público.')
                            self.repository.artifact(self.uid,relative,path.read_bytes())
                            self._files[relative] = stamp
                    return {'__musicalot_file__':relative}
            except OSError:
                pass
        return value

    def _decode(self, value):
        if isinstance(value, dict):
            if set(value)=={'__musicalot_file__'}:
                path = (self.directory / value['__musicalot_file__']).resolve()
                if not path.is_relative_to(self.directory):
                    raise ValueError('Caminho persistido inválido.')
                with self._file_lock:
                    if not path.exists():
                        content = self.repository.artifact(self.uid,value['__musicalot_file__'])
                        atomic_write(path,content.decode('utf-8'))
                return str(path)
            return {key:self._decode(item) for key,item in value.items()}
        if isinstance(value,list):
            return [self._decode(item) for item in value]
        return value

    def get(self, bucket, key, ttl=None):
        return self._decode(self.repository.get(self.uid,bucket,key,ttl))

    def put(self, bucket, key, value):
        self.repository.put(self.uid,bucket,key,self._encode(value))

    def put_many(self, bucket, entries):
        for key,value in entries:
            self.put(bucket,key,value)

    def values(self, bucket):
        return [self._decode(value) for value in self.repository.values(self.uid,bucket)]

    def counts(self, bucket):
        return self.repository.counts(self.uid,bucket)
