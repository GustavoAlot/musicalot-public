import json
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest
import spotify_scraper

from musicalot.extractor import ProgressTransport, export_playlist


class Response:
    status_code = 200
    def __init__(self, offset=0, count=100, total=250, revision='revision-1'):
        self.value = {'data': {'playlistV2': {'revisionId': revision, 'content': {'items': [{}] * count, 'totalCount': total}}}}

    def json(self):
        return self.value


class Transport:
    def __init__(self):
        self.response = Response()

    def get(self, *args, **kwargs):
        return self.response

    def close(self):
        pass


def test_progress_counts_offsets_not_requests():
    events = []
    transport = Transport()
    observer = ProgressTransport(transport, events.append)
    for offset, count in [(0, 100), (0, 100), (100, 100), (200, 50)]:
        transport.response = Response(offset, count)
        observer.get('https://api-partner.spotify.com/pathfinder/v1/query?' + urlencode({'variables': json.dumps({'offset': offset})}))
    assert [event['extracted'] for event in events] == [100, 100, 200, 250]
    assert observer.revisions == {'revision-1'}


def test_embed_fallback_is_never_claimed_complete(tmp_path, monkeypatch):
    class EmbedClient:
        def __init__(self, **kwargs):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def get_playlist(self, *args, **kwargs):
            return SimpleNamespace(total_tracks=100, tracks=[None] * 100)
    monkeypatch.setattr(spotify_scraper, 'SpotifyClient', EmbedClient)
    with pytest.raises(ValueError, match='embed'):
        export_playlist('https://open.spotify.com/playlist/0123456789ABCDEFGHIJKL', tmp_path / 'out', tmp_path / 'data')
    assert not (tmp_path / 'out.json').exists()
    state = json.loads((tmp_path / 'data/extractions/0123456789ABCDEFGHIJKL.json').read_text())
    assert state['stage'] == 'failed'
