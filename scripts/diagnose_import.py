"""Read-only comparison of one saved import with its remote playlist."""
import json
import sys
from pathlib import Path

from musicalot.importer import Importer
from musicalot.official_youtube import OfficialYouTube
from musicalot.store import Store
from diagnose_google import DiagnosticSession


def main(identity):
    importer = Importer(Store(Path('data')), None)
    job = importer.job(identity)
    rows = [r for r in importer.rows(identity) if r.get('decision') != 'skip']
    expected = [r['selected_video_id'] for r in rows]
    client = OfficialYouTube(Path('secrets/oauth.json'), DiagnosticSession())
    remote = client.playlist(job['playlist_id'])
    actual = [row.get('videoId') for row in remote['tracks']]
    added = job['added']
    print(json.dumps({'stage': job['stage'], 'saved_added': added, 'remote_count': len(actual),
        'marker_matches': job['marker'] in remote['description'],
        'matches_confirmed_prefix': actual == expected[:added],
        'matches_next_prefix': actual == expected[:added + 1],
        'next_video_already_present': expected[added] in actual if added < len(expected) else None}, ensure_ascii=True), flush=True)


if __name__ == '__main__':
    try:
        main(sys.argv[1])
    except Exception as exc:
        print(json.dumps({'diagnostic_failed': type(exc).__name__}), flush=True)
        raise SystemExit(1)
