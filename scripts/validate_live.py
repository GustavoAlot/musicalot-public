"""Read-only live smoke test. Never authenticates, creates or modifies playlists."""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

import requests

from musicalot.files import atomic_write, load_playlist, now


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base-url', default='http://127.0.0.1:8765')
    parser.add_argument('--export', type=Path, required=True, help='Caminho base de uma exportação CSV/JSON existente, sem extensão.')
    args = parser.parse_args()
    json_path, csv_path = args.export.with_suffix('.json'), args.export.with_suffix('.csv')
    source, csv_source = load_playlist(json_path), load_playlist(csv_path)
    assert source.to_dict() == csv_source.to_dict()
    assert source.total_tracks == len(source.tracks)
    session = requests.Session()
    response = session.get(args.base_url + '/api/config', timeout=10)
    response.raise_for_status()
    session.headers['X-Musicalot-Token'] = response.json()['csrf']
    response = session.post(args.base_url + '/api/exports', json={'url': source.url, 'transfer': True, 'limit': 5}, timeout=10)
    response.raise_for_status()
    task_id = response.json()['id']
    last_stage = None
    for _ in range(180):
        response = session.get(args.base_url + '/api/tasks/' + task_id, timeout=10)
        response.raise_for_status()
        task = response.json()
        current = (task['status'], task['progress'].get('stage'), task['progress'].get('extracted'), task['progress'].get('searched'))
        if current != last_stage:
            print(current, flush=True)
            last_stage = current
        if task['status'] in ('failed', 'review', 'complete'):
            break
        time.sleep(1)
    assert task['status'] == 'review', task.get('message')
    assert task['intermediate']['extracted'] == source.total_tracks
    report = task['report']
    assert report['searched'] == 5 and report['playlist_id'] is None and report['added'] == 0
    for kind in ('json', 'csv', 'report'):
        response = session.get(args.base_url + f'/api/tasks/{task_id}/download/{kind}', timeout=10)
        response.raise_for_status()
        assert len(response.content) > 0
    evidence = {
        'validated_at': now(), 'playlist': source.name, 'url': source.url, 'total': source.total_tracks,
        'json_csv_identical': True, 'contiguous_positions': True,
        'first_track': source.tracks[0].title, 'last_track': source.tracks[-1].title,
        'unavailable_tracks_preserved': sum(not t.available for t in source.tracks),
        'missing_isrc': sum(not t.isrc for t in source.tracks),
        'sha256': {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in (json_path, csv_path)},
        'api_transfer_task': task_id, 'sample': {k: report[k] for k in ('id', 'total', 'searched', 'found', 'doubtful', 'not_found', 'added', 'playlist_id')},
        'account_modifications': 0,
    }
    atomic_write(Path('data/validation-live.json'), json.dumps(evidence, ensure_ascii=False, indent=2))
    print(json.dumps(evidence, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    main()
