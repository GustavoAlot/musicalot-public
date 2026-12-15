import json
from pathlib import Path

import pytest

from musicalot.files import Playlist, Track, load_playlist, save_playlist
from musicalot.extractor import playlist_id


def test_unicode_and_duplicates_roundtrip(tmp_path):
    tracks = [Track(i, 'Canção, "azul"\nAo vivo', ['João; Silva', 'Björk'], 'Álbum', 123456) for i in (1, 2)]
    playlist = Playlist('Coleção', tracks, total_tracks=2)
    csv, json_path = save_playlist(playlist, tmp_path / 'playlist')
    assert load_playlist(csv).to_dict() == load_playlist(json_path).to_dict() == playlist.to_dict()
    assert len(load_playlist(csv).tracks) == 2
    assert load_playlist(csv).fingerprint() == playlist.fingerprint()


@pytest.mark.parametrize('mutation', [lambda p: setattr(p, 'total_tracks', 3), lambda p: setattr(p, 'complete', False), lambda p: setattr(p.tracks[0], 'position', 2)])
def test_incomplete_or_broken_order_never_published(tmp_path, mutation):
    playlist = Playlist('test', [Track(1, 'Song', ['Artist'])], total_tracks=1)
    mutation(playlist)
    with pytest.raises(ValueError):
        save_playlist(playlist, tmp_path / 'out')
    assert not (tmp_path / 'out.json').exists()


@pytest.mark.parametrize('url', ['http://open.spotify.com/playlist/'+'a'*22, 'https://evil.test/playlist/'+'a'*22, 'https://open.spotify.com.evil/playlist/'+'a'*22, 'https://user@open.spotify.com/playlist/'+'a'*22, 'https://open.spotify.com/track/'+'a'*22, 'https://open.spotify.com/playlist/x', 'https://open.spotify.com:443/playlist/'+'a'*22])
def test_url_validation(url):
    with pytest.raises(ValueError):
        playlist_id(url)


def test_valid_url():
    assert playlist_id('https://open.spotify.com/intl-pt/playlist/0123456789ABCDEFGHIJKL?si=anything') == '0123456789ABCDEFGHIJKL'


def test_independent_minimal_csv(tmp_path):
    path = tmp_path / 'own.csv'
    path.write_text('title,artists,duration_ms\nMúsica,João;Maria,123000\n', encoding='utf-8')
    playlist = load_playlist(path)
    assert playlist.tracks[0].artists == ['João', 'Maria']


def test_reject_mixed_csv_metadata(tmp_path):
    path = tmp_path / 'bad.csv'
    path.write_text('title,artists,playlist_total_tracks\nOne,A,2\nTwo,A,3\n', encoding='utf-8')
    with pytest.raises(ValueError, match='inconsistentes'):
        load_playlist(path)


def test_fingerprint_ignores_timestamp():
    p = Playlist('same', [Track(1, 'same', ['artist'])])
    identity = p.fingerprint()
    p.exported_at = 'later'
    assert identity == p.fingerprint()


def test_reject_invalid_artists(tmp_path):
    path = tmp_path / 'bad.json'
    path.write_text(json.dumps({'name': 'bad', 'tracks': [{'position': 1, 'title': 's', 'artists': 'not a list'}]}))
    with pytest.raises(ValueError):
        load_playlist(path)
