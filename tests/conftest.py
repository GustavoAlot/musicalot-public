"""Optional real PostgreSQL contract tests, restricted to a dedicated local database."""
import os
from urllib.parse import urlsplit

import pytest


@pytest.fixture
def repository_factory(tmp_path):
    repositories=[]
    def create(key):
        from musicalot.persistence import Repository
        dsn=os.getenv('MUSICALOT_TEST_DATABASE_URL')
        if dsn:
            from psycopg import connect
            from musicalot.database_tls import database_ssl_options
            target=urlsplit(dsn)
            if target.hostname not in ('localhost','127.0.0.1') or not target.path.startswith('/musicalot_test_'):
                raise ValueError('Integration tests require a dedicated local musicalot_test_* database.')
            with connect(dsn,**database_ssl_options(dsn)) as db:
                db.execute('DROP SCHEMA IF EXISTS musicalot CASCADE')
            repo=Repository(key,database_url=dsn)
        else:
            repo=Repository(key,test_sqlite=tmp_path/'records.sqlite3')
        repositories.append(repo)
        return repo
    yield create
    for repo in repositories:
        repo.close()
