"""Public authorization and tenant boundaries with simulated Google responses."""
import base64
import hashlib
from urllib.parse import parse_qs,urlparse

import pytest

pytest.importorskip('cryptography')
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from musicalot.deployment import PublicSettings
from musicalot.persistence import Repository
from musicalot.public import COOKIE,create_public_app,digest


class Response:
    def __init__(self,data,status=200):
        self.data,self.status_code,self.headers = data,status,{}
    def json(self):
        return self.data


class Google:
    def __init__(self):
        self.calls=[]
        self.during_exchange=None
    def post(self,url,**kwargs):
        self.calls.append((url,kwargs))
        if url.endswith('/revoke'):
            return Response({})
        if self.during_exchange:
            self.during_exchange()
        code=kwargs['data']['code']
        return Response({'access_token':'access-'+code,'refresh_token':'refresh-'+code,'expires_in':3600,
            'token_type':'Bearer','scope':'openid https://www.googleapis.com/auth/youtube'})
    def get(self,url,**kwargs):
        self.calls.append((url,kwargs))
        return Response({'sub':kwargs['headers']['Authorization'].removeprefix('Bearer access-')})
    def request(self,method,url,**kwargs):
        self.calls.append((url,kwargs))
        code=kwargs['headers']['Authorization'].removeprefix('Bearer access-')
        return Response({'items':[{'id':'channel-'+code,'snippet':{'title':'Account '+code,'customUrl':'@'+code}}]})


@pytest.fixture
def public_app(tmp_path,repository_factory):
    settings=PublicSettings('https://music.example','postgresql://db.example/app',Fernet.generate_key().decode(),
        'unit.apps.googleusercontent.com','operator-secret','support@example.com',tmp_path/'cache')
    repository=repository_factory(settings.encryption_key)
    google=Google()
    app=create_public_app(settings,repository=repository,google_session=google)
    with TestClient(app,base_url=settings.origin) as client:
        yield app,client,google


def login(client,code='first'):
    before=client.get('/api/config')
    csrf=before.json()['csrf']
    started=client.post('/api/auth/start',headers={'X-Musicalot-Token':csrf}).json()
    query=parse_qs(urlparse(started['url']).query)
    response=client.get('/api/auth/callback',params={'state':query['state'][0],'code':code},follow_redirects=False)
    assert response.status_code==303 and response.headers['location'].endswith('status=connected')
    return client.get('/api/config').json(),query


def test_anonymous_access_does_not_reveal_user_tasks_or_allow_setup(public_app):
    app,client,_=public_app
    response=client.get('/api/config')
    config=response.json()
    assert config['mode']=='public' and not config['logged_in'] and not config['operator_configurable']
    assert 'Secure' in response.headers['set-cookie'] and 'HttpOnly' in response.headers['set-cookie']
    assert client.get('/api/tasks').status_code==401
    assert client.post('/api/exports',json={'url':'invalid'}).status_code==403
    headers={'X-Musicalot-Token':config['csrf']}
    assert client.post('/api/auth/client',headers=headers,files={'file':('client.json',b'{}')}).status_code==404
    assert client.post('/api/auth/start',headers=headers|{'Origin':'https://evil.example'}).status_code==403
    assert client.get('/api/config',headers={'Host':'evil.example'}).status_code==400


def test_google_login_rotates_cookie_verifies_identity_and_uses_pkce(public_app):
    app,client,google=public_app
    client.get('/api/config')
    previous=client.cookies.get(COOKIE)
    config,query=login(client)
    assert previous!=client.cookies.get(COOKIE)
    assert config['logged_in'] and config['connected'] and config['account']['name']=='Account first'
    exchange=next(data for url,data in google.calls if url.endswith('/token'))['data']
    challenge=base64.urlsafe_b64encode(hashlib.sha256(exchange['code_verifier'].encode()).digest()).rstrip(b'=').decode()
    assert query['code_challenge']==[challenge] and 'openid' in query['scope'][0]
    assert exchange['redirect_uri']=='https://music.example/api/auth/callback'
    assert all(secret not in str(config) for secret in ('access-first','refresh-first','operator-secret'))
    repository=app.state.repository
    assert repository.session(digest(previous))['uid'] is None
    assert not (app.state.settings.cache_dir/config['account_id']/'secrets/oauth.json').exists()


def test_two_accounts_cannot_read_review_resume_or_download_each_others_tasks(public_app):
    app,first,_=public_app
    a,_=login(first,'first')
    second=TestClient(app,base_url='https://music.example')
    try:
        b,_=login(second,'second')
        assert a['account_id']!=b['account_id']
        app.state.tenants.app(a['account_id']).state.store.put('tasks','private-task',{'id':'private-task','status':'review','created_at':'2026-12-15','progress':{}})
        assert [task['id'] for task in first.get('/api/tasks').json()]==['private-task']
        assert second.get('/api/tasks').json()==[]
        assert second.get('/api/tasks/private-task').status_code==404
        headers={'X-Musicalot-Token':b['csrf']}
        for action in ('pause','resume','apply','review'):
            payload={'confirm':True} if action=='apply' else {'position':1,'skip':True} if action=='review' else {}
            assert second.post('/api/tasks/private-task/'+action,headers=headers,json=payload).status_code==404
        assert second.get('/api/tasks/private-task/download/json').status_code==404
    finally:
        second.close()


def test_callback_cannot_be_replayed_from_another_browser(public_app):
    app,client,_=public_app
    config=client.get('/api/config').json()
    started=client.post('/api/auth/start',headers={'X-Musicalot-Token':config['csrf']}).json()
    state=parse_qs(urlparse(started['url']).query)['state'][0]
    another=TestClient(app,base_url='https://music.example')
    another.get('/api/config')
    assert another.get('/api/auth/callback',params={'state':state,'code':'first'},follow_redirects=False).headers['location'].endswith('failed')
    another.close()
    good=client.get('/api/auth/callback',params={'state':state,'code':'first'},follow_redirects=False)
    assert good.headers['location'].endswith('connected')
    assert client.get('/api/auth/callback',params={'state':state,'code':'first'},follow_redirects=False).headers['location'].endswith('failed')


def test_cancellation_during_exchange_never_saves_tokens(public_app):
    app,client,google=public_app
    config=client.get('/api/config').json()
    started=client.post('/api/auth/start',headers={'X-Musicalot-Token':config['csrf']}).json()
    state=parse_qs(urlparse(started['url']).query)['state'][0]
    session=digest(client.cookies.get(COOKIE))
    google.during_exchange=lambda:app.state.repository.cancel_flow(session)
    result=client.get('/api/auth/callback',params={'state':state,'code':'first'},follow_redirects=False)
    assert result.headers['location'].endswith('failed')
    assert not client.get('/api/config').json()['logged_in']
    with app.state.repository.connection() as db:
        assert db.execute(f'SELECT COUNT(*) FROM {app.state.repository.table("tokens")}').fetchone()[0]==0


def test_pending_login_has_a_working_link_when_popup_is_blocked(public_app):
    _,client,_=public_app
    config=client.get('/api/config').json()
    started=client.post('/api/auth/start',headers={'X-Musicalot-Token':config['csrf']}).json()
    assert client.get('/api/config').json()['auth']['url']==started['url']


def test_delete_revokes_only_current_user_and_removes_cached_files(public_app):
    app,client,google=public_app
    config,_=login(client)
    uid=config['account_id']
    store=app.state.tenants.app(uid).state.store
    source=store.directory/'source.json'
    source.write_text('{}')
    store.put('tasks','task',{'source':str(source)})
    result=client.post('/api/account/delete',headers={'X-Musicalot-Token':config['csrf']})
    assert result.status_code==200
    assert app.state.repository.token(uid) is None
    assert not (app.state.settings.cache_dir/uid).exists()
    assert not client.get('/api/config').json()['logged_in']
    assert any(url.endswith('/revoke') for url,_ in google.calls)


def test_public_policy_and_health_pages_do_not_require_login(public_app):
    _,client,_=public_app
    for path in ('/', '/privacy','/terms','/healthz','/readyz','/static/app.js'):
        assert client.get(path).status_code==200
    robots = client.get('/robots.txt')
    assert robots.status_code == 200
    assert robots.headers['content-type'].startswith('text/plain')
    assert robots.text.splitlines() == ['User-agent: *', 'Disallow: /api/']
    assert 'support@example.com' in client.get('/privacy').text


def test_unchanged_tracks_are_not_downloaded_again(public_app):
    app,client,_=public_app
    config,_=login(client)
    store=app.state.tenants.app(config['account_id']).state.store
    store.put('imports','import',{'id':'import','name':'Test','stage':'review','total':1,'source_total':1,'playlist_id':None,'added':0})
    row={'track':{'position':1,'title':'Track'},'status':'found','decision':'automatic','selected_video_id':'aaaaaaaaaaa','candidates':[]}
    store.put('tracks:import','1',row)
    store.put('tasks','task',{'id':'task','status':'review','created_at':'2026-12-15','import_id':'import'})
    first=client.get('/api/tasks/task').json()['report']
    assert len(first['tracks'])==1
    second=client.get('/api/tasks/task',params={'tracks_revision':first['tracks_revision']}).json()['report']
    assert 'tracks' not in second and second['pending']==0
    store.put('tracks:import','2',row|{'decision':'skip'})
    third=client.get('/api/tasks/task',params={'tracks_revision':first['tracks_revision']}).json()['report']
    assert len(third['tracks'])==2
