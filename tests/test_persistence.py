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
def repository(repository_factory):
    repo = repository_factory(Fernet.generate_key().decode())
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
    assert first.revision('tracks')!=first.revision('missing')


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
        saved = repository.execute(db,f'SELECT value FROM {repository.table("tokens")} WHERE namespace=?',('first',)).fetchone()[0]
    assert b'first-access' not in saved and b'first-refresh' not in saved
    assert repository.token('first')==first
    repository.new_session('one','csrf','first',time.time()+100)
    repository.new_session('two','csrf','second',time.time()+100)
    repository.delete_user('first')
    assert repository.token('first') is None and repository.session('one') is None
    assert repository.token('second')['access_token']=='second-access' and repository.session('two') is not None


def test_encrypted_token_cannot_be_transplanted_to_another_user(repository):
    repository.token('first',{'access_token':'first-access'})
    repository.token('second',{'access_token':'second-access'})
    with repository.connection() as db:
        encrypted=repository.execute(db,f'SELECT value FROM {repository.table("tokens")} WHERE namespace=?',('first',)).fetchone()[0]
        repository.execute(db,f'UPDATE {repository.table("tokens")} SET value=? WHERE namespace=?',(encrypted,'second'))
    with pytest.raises(ValueError,match='pertence'):
        repository.token('second')


def test_deleted_account_rejects_late_writes_even_after_new_consent(repository,tmp_path):
    old=PersistentStore(repository,'first',tmp_path/'old',{})
    old.put('tasks','before',{'id':'before'})
    repository.delete_user('first')
    with pytest.raises(ValueError,match='encerrada'):
        old.put('tasks','late',{'id':'late'})
    repository.enable_user('first')
    new=PersistentStore(repository,'first',tmp_path/'new',{})
    new.put('tasks','new',{'id':'new'})
    with pytest.raises(ValueError,match='encerrada'):
        old.token_store.save({'access_token':'late-secret'})
    assert [row['id'] for row in new.values('tasks')]==['new']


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
        db.execute(f'UPDATE {repository.table("flows")} SET expires=0')
    assert repository.flow('first','state') is None


def test_refresh_uses_the_encrypted_vault_without_writing_token_files(repository,tmp_path):
    from musicalot.official_youtube import OfficialYouTube
    from test_official_youtube import Session,Response
    store=PersistentStore(repository,'first',tmp_path/'cache',{})
    store.token_store.save({'access_token':'expired-access','refresh_token':'retained-refresh','expires_at':0,
        'expires_in':3600,'token_type':'Bearer','scope':'https://www.googleapis.com/auth/youtube'})
    session=Session(Response({'access_token':'renewed-access','expires_in':3600,'token_type':'Bearer'}),
                    Response({'items':[{'snippet':{'title':'Test'}}]}))
    token_path=tmp_path/'unused/oauth.json'
    adapter=OfficialYouTube(token_path,session,config={'client_id':'unit','client_secret':'unit-secret'},token_store=store.token_store)
    assert adapter.account()['accountName']=='Test'
    assert store.token_store.load()['refresh_token']=='retained-refresh'
    assert store.token_store.load()['access_token']=='renewed-access'
    assert not token_path.exists()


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
