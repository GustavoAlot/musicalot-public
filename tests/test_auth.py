"""OAuth protocol/security tests. No production credentials or Google account mutations."""
import base64
import hashlib
import json
import time
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from musicalot.auth import BrowserOAuth, save_token
from musicalot.credentials import client_config, parse_client
from musicalot.web import create_app


CLIENT = {'installed': {'client_id': '123-unit-test.apps.googleusercontent.com', 'client_secret': 'unit-test-secret',
                        'redirect_uris': ['http://localhost'], 'token_uri': 'https://evil.test/token'}}
TOKEN = {'access_token': 'unit-test-access', 'refresh_token': 'unit-test-refresh',
         'scope': 'https://www.googleapis.com/auth/youtube', 'token_type': 'Bearer', 'expires_in': 3600}


class TokenEndpoint:
    def __init__(self, payload=None, code=200):
        self.calls = []
        self.payload = TOKEN if payload is None else payload
        self.code = code

    def post(self, url, data):
        self.calls.append((url, data))
        endpoint = self
        class Response:
            status_code = endpoint.code
            def json(self):
                return endpoint.payload
        return Response()


def test_authorization_code_pkce_and_single_use(tmp_path):
    endpoint = TokenEndpoint()
    flow = BrowserOAuth(tmp_path / 'oauth.json', endpoint)
    result = flow.begin(parse_client(CLIENT), 'http://127.0.0.1:8765/api/auth/callback')
    query = parse_qs(urlparse(result['url']).query)
    assert query['code_challenge_method'] == ['S256']
    assert query['access_type'] == ['offline']
    assert 'unit-test-secret' not in result['url']
    flow.complete(query['state'][0], 'unit-auth-code')
    sent = endpoint.calls[0][1]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(sent['code_verifier'].encode()).digest()).rstrip(b'=').decode()
    assert query['code_challenge'] == [challenge]
    assert endpoint.calls[0][0] == 'https://oauth2.googleapis.com/token'
    saved = json.loads((tmp_path / 'oauth.json').read_text())
    assert saved['expires_at'] > time.time() + 3500
    with pytest.raises(ValueError):
        flow.complete(query['state'][0], 'unit-auth-code')
    assert len(endpoint.calls) == 1


def test_bad_state_never_exchanges_code(tmp_path):
    endpoint = TokenEndpoint()
    flow = BrowserOAuth(tmp_path / 'oauth.json', endpoint)
    flow.begin(parse_client(CLIENT), 'http://127.0.0.1:8765/api/auth/callback')
    with pytest.raises(ValueError, match='não corresponde'):
        flow.complete('wrong', 'code')
    assert endpoint.calls == [] and not (tmp_path / 'oauth.json').exists()


def test_cancel_during_token_request_does_not_save_credentials(tmp_path):
    endpoint = TokenEndpoint()
    flow = BrowserOAuth(tmp_path / 'oauth.json', endpoint)
    original_post = endpoint.post
    def post(url, data):
        flow.cancel()
        return original_post(url, data)
    endpoint.post = post
    result = flow.begin(parse_client(CLIENT), 'http://127.0.0.1:8765/api/auth/callback')
    state = parse_qs(urlparse(result['url']).query)['state'][0]
    with pytest.raises(ValueError, match='cancelada'):
        flow.complete(state, 'code')
    assert not (tmp_path / 'oauth.json').exists()


@pytest.mark.parametrize('reason', ['expired', 'denied', 'cancelled'])
def test_cancelled_or_expired_authorization(tmp_path, reason):
    endpoint = TokenEndpoint()
    flow = BrowserOAuth(tmp_path / 'oauth.json', endpoint)
    result = flow.begin(parse_client(CLIENT), 'http://127.0.0.1:8765/api/auth/callback')
    state = parse_qs(urlparse(result['url']).query)['state'][0]
    if reason == 'expired':
        flow.pending['expires'] = 0
    elif reason == 'cancelled':
        flow.cancel()
    with pytest.raises(ValueError):
        flow.complete(state, 'code', denied=reason == 'denied')
    assert endpoint.calls == []


def test_missing_youtube_permission_not_saved(tmp_path):
    with pytest.raises(ValueError, match='permissão'):
        save_token(TOKEN | {'scope': 'profile'}, tmp_path / 'oauth.json')
    assert not (tmp_path / 'oauth.json').exists()


def test_token_endpoint_rejection_does_not_expose_body(tmp_path):
    flow = BrowserOAuth(tmp_path / 'oauth.json', TokenEndpoint({'error_description': 'unit-test-secret'}, 400))
    result = flow.begin(parse_client(CLIENT), 'http://127.0.0.1:8765/api/auth/callback')
    state = parse_qs(urlparse(result['url']).query)['state'][0]
    with pytest.raises(ValueError) as error:
        flow.complete(state, 'code')
    assert 'unit-test-secret' not in str(error.value)


@pytest.mark.parametrize('value', [{}, {'type': 'service_account'}, {'installed': {'client_id': 'invalid', 'client_secret': 'x'}}])
def test_reject_non_oauth_configuration(value):
    with pytest.raises(ValueError):
        parse_client(value)


def test_web_client_requires_exact_redirect(tmp_path):
    config = parse_client({'web': CLIENT['installed']})
    with pytest.raises(ValueError, match='retorno'):
        BrowserOAuth(tmp_path / 'oauth.json').begin(config, 'http://127.0.0.1:8765/api/auth/callback')


def test_operator_can_configure_a_browser_client_without_an_upload(monkeypatch):
    monkeypatch.setenv('YTMUSIC_CLIENT_ID', '123-unit-test.apps.googleusercontent.com')
    monkeypatch.setenv('YTMUSIC_CLIENT_SECRET', 'unit-test-secret')
    monkeypatch.setenv('YTMUSIC_CLIENT_TYPE', 'web')
    monkeypatch.setenv('YTMUSIC_REDIRECT_URI', 'http://127.0.0.1:8765/api/auth/callback')
    config = client_config()
    assert config['kind'] == 'web'
    assert config['redirect_uris'] == ['http://127.0.0.1:8765/api/auth/callback']


def test_legacy_environment_credentials_keep_the_device_flow(monkeypatch):
    monkeypatch.setenv('YTMUSIC_CLIENT_ID', '123-unit-test.apps.googleusercontent.com')
    monkeypatch.setenv('YTMUSIC_CLIENT_SECRET', 'unit-test-secret')
    monkeypatch.delenv('YTMUSIC_CLIENT_TYPE', raising=False)
    assert client_config()['kind'] == 'device'


def test_invalid_operator_client_type_is_rejected(monkeypatch):
    monkeypatch.setenv('YTMUSIC_CLIENT_ID', '123-unit-test.apps.googleusercontent.com')
    monkeypatch.setenv('YTMUSIC_CLIENT_SECRET', 'unit-test-secret')
    monkeypatch.setenv('YTMUSIC_CLIENT_TYPE', 'invalid')
    with pytest.raises(ValueError, match='YTMUSIC_CLIENT_TYPE'):
        client_config()


def test_client_upload_and_callback_api_do_not_leak_secrets(tmp_path, monkeypatch):
    monkeypatch.delenv('YTMUSIC_CLIENT_ID', raising=False)
    monkeypatch.delenv('YTMUSIC_CLIENT_SECRET', raising=False)
    app = create_app(tmp_path / 'data')
    app.state.browser_oauth.session = TokenEndpoint()
    class Account:
        def __init__(self, *args):
            pass
        def account(self):
            return {'accountName': 'Test Account', 'channelHandle': '@unit-test'}
    monkeypatch.setattr('musicalot.web.YouTube', Account)
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        headers = {'X-Musicalot-Token': client.get('/api/config').json()['csrf']}
        response = client.post('/api/auth/client', headers=headers, files={'file': ('client.json', json.dumps(CLIENT))})
        assert response.status_code == 200
        assert 'unit-test-secret' not in response.text
        started = client.post('/api/auth/start', headers=headers).json()
        assert started['method'] == 'browser'
        state = parse_qs(urlparse(started['url']).query)['state'][0]
        callback = client.get('/api/auth/callback', params={'state': state, 'code': 'unit-test-code'}, follow_redirects=False)
        assert callback.status_code == 303 and callback.headers['location'].endswith('status=connected')
        config = client.get('/api/config')
        assert config.json()['connected'] is True
        assert config.json()['account']['name'] == 'Test Account'
        assert all(secret not in config.text for secret in ('unit-test-secret','unit-test-access','unit-test-refresh'))
        assert client.post('/api/auth/disconnect', headers=headers).status_code == 200
        assert client.get('/api/config').json()['connected'] is False
    app.state.executor.shutdown(wait=True)
