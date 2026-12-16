"""Serve the real interface with fictional data for portfolio screenshots.

Standard library only. No database, credentials, provider calls or real writes.
Run: python scripts/showcase.py --port 8767
"""
import argparse
import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

STATIC = Path(__file__).resolve().parents[1] / 'src' / 'musicalot' / 'static'
SCENES = {'landing', 'workspace', 'review'}


def fixture():
    tracks = []
    for position, (title, artist, score) in enumerate([
        ('Horizonte aberto', 'Banda Aurora', .96),
        ('Depois da chuva', 'Clara do Sol', .48),
        ('Mapa das estrelas', 'Estação Lunar', None),
        ('Um novo começo', 'Banda Aurora', .89),
        ('Perto do mar', 'Trio Horizonte', .82),
    ], 1):
        candidates = [] if score is None else [{
            'video_id': f'demo{position:07d}', 'title': title,
            'artists': [artist], 'album': 'Coleção demonstrativa',
            'duration_seconds': 210 + position * 8, 'confidence': score,
            'official': True, 'reasons': [],
        }]
        if position == 2:
            candidates.append({**candidates[0], 'video_id': 'demo0000020',
                               'title': title + ' (ao vivo)', 'confidence': .43})
        found = score is not None and score > .5
        tracks.append({
            'track': {'position': position, 'title': title, 'artists': [artist],
                      'album': 'Coleção demonstrativa', 'duration_ms': (210 + position * 8) * 1000},
            'status': 'found' if found else 'not_found' if score is None else 'doubtful',
            'decision': 'automatic' if found else None,
            'selected_video_id': candidates[0]['video_id'] if found else None,
            'candidates': candidates,
        })
    task = {
        'id': 'showcase-transfer', 'status': 'review', 'mode': 'transfer',
        'import_id': 'showcase-import', 'intermediate': {'name': 'Rotas e descobertas'},
        'progress': {'name': 'Rotas e descobertas', 'stage': 'review', 'total': 5, 'searched': 5},
        'report': {'name': 'Rotas e descobertas', 'stage': 'review', 'total': 5,
                   'source_total': 5, 'searched': 5, 'found': 3, 'doubtful': 1,
                   'not_found': 1, 'errors': 0, 'added': 0, 'pending': 2,
                   'skipped': 0, 'tracks': tracks},
    }
    extraction = {
        'id': 'showcase-export', 'status': 'complete', 'mode': 'export',
        'intermediate': {'name': 'Domingo sem pressa'},
        'progress': {'name': 'Domingo sem pressa', 'stage': 'complete', 'total': 18, 'extracted': 18},
    }
    return [task, extraction]


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC), **kwargs)

    def send(self, body, content_type='text/html; charset=utf-8', status=200):
        payload = body.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(payload)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        parsed = urlsplit(self.path)
        scene = parse_qs(parsed.query).get('scene', ['workspace'])[0]
        if scene not in SCENES:
            return self.send('Unknown scene', status=404)
        if parsed.path == '/':
            html = (STATIC / 'index.html').read_text(encoding='utf-8')
            html = html.replace('/static/app.js?v=5', '/showcase.js?scene=' + scene)
            return self.send(html)
        if parsed.path == '/showcase.js':
            selected = "'showcase-transfer'" if scene == 'review' else 'null'
            return self.send(
                "import {createApplication} from '/static/ui.mjs';\n"
                "createApplication(document, {poll:false, selected:" + selected + ", request: async(path,init={}) => {\n"
                "if (init.method && init.method !== 'GET') throw Error('Demonstração com dados fictícios: nenhuma operação real é executada.');\n"
                "const response=await fetch('/showcase-api'+path+'?scene=" + scene + "');\n"
                "if(!response.ok) throw Error('Recurso indisponível na demonstração.'); return response.json(); }});",
                'text/javascript; charset=utf-8')
        if parsed.path.startswith('/showcase-api/'):
            endpoint = parsed.path.removeprefix('/showcase-api')
            config = {'mode': 'public', 'logged_in': scene != 'landing',
                      'connected': scene != 'landing', 'csrf': 'fictional-showcase',
                      'oauth_configured': True, 'tokens_saved': scene != 'landing',
                      'account': {'name': 'Conta demonstrativa'}, 'auth': {'stage': 'idle'}}
            tasks = fixture()
            values = {'/config': config, '/tasks': [] if scene == 'landing' else tasks,
                      '/tasks/showcase-transfer': tasks[0]}
            if endpoint in values:
                return self.send(json.dumps(values[endpoint], ensure_ascii=False), 'application/json; charset=utf-8')
            return self.send('{}', 'application/json', 404)
        if parsed.path.startswith('/static/'):
            # Serve only the application's existing static assets.
            filename = parsed.path.removeprefix('/static/')
            if '/' in filename or '\\' in filename or filename.startswith('.'):
                return self.send('Not found', status=404)
            self.path = '/' + filename
            return super().do_GET()
        return self.send('Not found', status=404)

    def list_directory(self, path):
        self.send('Not found', status=404)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8767)
    args = parser.parse_args()
    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    print(f'Showcase local: http://127.0.0.1:{server.server_port}/?scene=workspace', flush=True)
    print('Scenes: landing, workspace, review. All data is fictional.', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
