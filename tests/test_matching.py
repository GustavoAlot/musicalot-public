from musicalot.files import Track
import pytest

from musicalot.matching import candidate, classify_candidates, match, versions


def song(video='aaaaaaaaaaa', title='Example Song', artists=None, seconds=200, album='Album'):
    return {'videoId': video, 'title': title, 'artists': [{'name': a} for a in (artists or ['Artist'])], 'duration_seconds': seconds, 'album': {'name': album}, 'videoType': 'MUSIC_VIDEO_TYPE_ATV'}


def test_does_not_pick_first_result():
    source = Track(1, 'Example Song', ['Artist'], 'Album', 200000)
    result = match(source, [song('bbbbbbbbbbb', title='Another Song'), song()])
    assert result['selected_video_id'] == 'aaaaaaaaaaa'
    assert result['status'] == 'found'


def test_cover_and_live_penalties():
    source = Track(1, 'Example Song', ['Artist'], 'Album', 200000)
    for title in ['Example Song (Cover)', 'Example Song - Live', 'Example Song (Remix)']:
        assert candidate(source, song(title=title))['confidence'] < candidate(source, song())['confidence']


def test_wrong_artist_still_reduces_confidence():
    source = Track(1, 'Example Song', ['Artist'], 'Album', 200000)
    assert candidate(source, song(artists=['Cover Band']))['confidence'] < candidate(source, song())['confidence']


def test_nearby_candidates_are_accepted_when_best_exceeds_fifty_percent():
    source = Track(1, 'Example Song', ['Artist'], 'Album', 200000)
    result = match(source, [song(), song('bbbbbbbbbbb')])
    assert result['status'] == 'found'
    assert result['selected_video_id'] == 'aaaaaaaaaaa'


def test_missing_duration_does_not_block_acceptance_above_fifty_percent():
    source = Track(1, 'Example Song', ['Artist'])
    assert match(source, [song()])['status'] == 'found'


@pytest.mark.parametrize('score, accepted', [(0.4999, False), (0.50, False), (0.5001, True), (0.51, True), (0.69, True)])
def test_strict_fifty_percent_boundary(score, accepted):
    result = classify_candidates([{'video_id': 'aaaaaaaaaaa', 'confidence': score}])
    assert (result['status'] == 'found') is accepted
    assert result['selected_video_id'] == ('aaaaaaaaaaa' if accepted else None)
    assert result['decision'] == ('automatic' if accepted else None)


def test_best_candidate_wins_without_minimum_margin():
    result = classify_candidates([{'video_id': 'aaaaaaaaaaa', 'confidence': .59}, {'video_id': 'bbbbbbbbbbb', 'confidence': .591}])
    assert result['selected_video_id'] == 'bbbbbbbbbbb'


def test_no_candidates_and_unavailable():
    source = Track(1, 'Example Song', ['Artist'])
    assert match(source, [])['status'] == 'not_found'
    assert match(source, [song() | {'isAvailable': False}])['status'] == 'not_found'


def test_live_forever_not_live_recording():
    assert 'live' not in versions('Live Forever')
    assert 'live' in versions('Live Forever - Live at Wembley')


def test_isrc_conflict_overrides_metadata():
    source = Track(1, 'Example Song', ['Artist'], 'Album', 200000, isrc='USABC1234567')
    assert match(source, [song() | {'isrc': 'USABC7654321'}])['status'] == 'not_found'
