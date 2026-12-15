"""Persistence contract and isolation without contacting a hosted database."""
import json
import time
from dataclasses import replace

import pytest

pytest.importorskip('cryptography')
from cryptography.fernet import Fernet
from musicalot.deployment import PublicSettings
from musicalot.persistence import PersistentStore, Repository


@pytest.fixture
def repository(tmp_path):
    repo = Repository(Fernet.generate_key().decode(),test_sqlite=tmp_path/'records.sqlite3')
    yield repo
    repo.close()


def test_namespaces_with_identical_keys_and_counts_are_isolated(repository,tmp_path):
    first = PersistentStore(repository,'first',tmp_path/'first',{})
    second = PersistentStore(repository,'second',tmp_path/'second',{})
    first.put('tracks','same',{'status':'found','decision':'automatic'})
    second.put('tracks','same',{'status':'not_found','decision':None})
    assert first.counts('tracks') == [('found','automatic',1)]
    assert second.counts('tracks') == [('not_found',None,1)]
    assert first.get('tracks','same')['decision']=='automatic'
    assert len(second.values('tracks'))==1


def test_files_restore_after_loss_of_entire_cache_with_new_directory(repository,tmp_path):
    first = PersistentStore(repository,'first',tmp_path/'old',{})
    file = first.directory/'uploads'/'source.json'
    file.parent.mkdir()
    payload = {'name':'Álbum','tracks':[]}
    file.write_text(json.dumps(payload),encoding='utf-8')
    first.put('tasks','same',{'source':str(file),'progress':{'file':str(file)}})
    file.unlink()
    restored = PersistentStore(repository,'first',tmp_path/'new',{})
    task = restored.get('tasks','same')
    assert task['source']==str(restored.directory/'uploads/source.json')
    assert json.loads((restored.directory/'uploads/source.json').read_text())==payload
    assert task['progress']['file']==task['source']
    with pytest.raises(ValueError,match='desta conta'):
        repository.artifact('another','uploads/source.json')


def test_persisted_paths_cannot_escape_user_cache(repository,tmp_path):
    store = PersistentStore(repository,'first',tmp_path/'cache',{})
    repository.put('first','tasks','bad',{'source':{'__musicalot_file__':'../other/source.json'}})
    with pytest.raises(ValueError,match='Caminho'):
        store.get('tasks','bad')
    assert not (tmp_path/'other').exists()


def test_oauth_tokens_are_encrypted_and_deletion_is_tenant_scoped(repository):
    first = {'access_token':'first-access','refresh_token':'first-refresh'}
    repository.token('first',first)
    repository.token('second',{'access_token':'second-access'})
    with repository.connection() as db:
        saved = db.execute('SELECT value FROM musicalot_tokens WHERE namespace=?',('first',)).fetchone()[0]
    assert b'first-access' not in saved and b'first-refresh' not in saved
    assert repository.token('first')==first
    repository.new_session('one','csrf','first',time.time()+100)
    repository.new_session('two','csrf','second',time.time()+100)
    repository.delete_user('first')
    assert repository.token('first') is None and repository.session('one') is None
    assert repository.token('second')['access_token']=='second-access' and repository.session('two') is not None


def test_flow_is_bound_to_session_single_use_and_cancelled_while_exchanging(repository):
    repository.flow('first','state','verifier')
    assert repository.flow('second','state') is None
    assert repository.flow('first','wrong') is None
    assert repository.flow('first','state')=='verifier'
    assert repository.flow('first','state') is None
    repository.cancel_flow('first')
    assert not repository.finish_flow('first','state')


def test_expired_sessions_and_flows_are_not_accepted(repository):
    repository.new_session('expired','csrf','first',time.time()-1)
    assert repository.session('expired') is None
    repository.flow('first','state','verifier')
    with repository.connection() as db:
        db.execute('UPDATE musicalot_flows SET expires=0')
    assert repository.flow('first','state') is None


def test_public_settings_reject_insecure_origin_and_hide_secrets(tmp_path):
    settings = PublicSettings('https://music.example','postgresql://user:private-db-password@db.example/app',
        Fernet.generate_key().decode(),'unit.apps.googleusercontent.com','private-client-secret','support@example.com',tmp_path)
    assert 'private-db-password' not in repr(settings) and 'private-client-secret' not in repr(settings)
    assert settings.oauth_config['redirect_uris']==['https://music.example/api/auth/callback']
    for origin in ('http://music.example','https://music.example/path','https://name:password@music.example'):
        with pytest.raises(ValueError):
            replace(settings,public_url=origin)
    with pytest.raises(ValueError,match='Session'):
        replace(settings,database_url='postgresql://db.example:6543/app')
