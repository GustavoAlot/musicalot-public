from fastapi.testclient import TestClient

from musicalot.web import create_app


def test_local_ui_and_request_protection(tmp_path):
    app = create_app(tmp_path / 'data')
    with TestClient(app) as client:
        home = client.get('/')
        assert home.status_code == 200 and 'musicalot' in home.text
        assert "frame-ancestors 'none'" in home.headers['content-security-policy']
        assert client.get('/static/app.js').status_code == 200
        assert client.get('/api/config').json()['connected'] is False
        assert client.post('/api/exports', json={'url': 'invalid'}).status_code == 403
        csrf = client.get('/api/config').json()['csrf']
        headers = {'X-Musicalot-Token': csrf}
        assert client.post('/api/exports', json={'url': 'invalid'}, headers=headers).status_code == 400
        assert client.post('/api/exports', json={'url': 'invalid'}, headers=headers | {'origin': 'https://evil.test'}).status_code == 403
        assert client.get('/api/tasks/nonexistent').status_code == 404
        assert client.get('/api/config', headers={'host': 'evil.test'}).status_code == 400
        assert client.post('/api/imports', headers=headers, files={'file': ('bad.json', b'{"name":"bad","tracks":[]}garbage')}).status_code == 400
        assert client.get('/api/tasks').json() == []
    app.state.executor.shutdown(wait=True)
