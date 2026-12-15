"""Controlled API responses; these tests never contact or modify Google accounts."""
import json
import time

import pytest
import requests

from musicalot.google_api import ConnectionIssue, PlaylistConflict, RequestRejected, parse_response
from musicalot.official_youtube import OfficialYouTube


class Response:
    def __init__(self, data, status=200):
        self.data, self.status_code, self.headers = data, status, {}

    def json(self):
        return self.data


class Session:
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        result = self.responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    def post(self, url, **kwargs):
        return self.request('POST', url, **kwargs)


@pytest.fixture
def destination(tmp_path, monkeypatch):
    from musicalot import official_youtube
    monkeypatch.setattr(official_youtube.time, 'sleep', lambda _: None)
    monkeypatch.setattr(official_youtube, 'client_config', lambda _: {'client_id': 'test-id', 'client_secret': 'test-secret'})
    path = tmp_path / 'oauth.json'
    path.write_text(json.dumps({'access_token': 'test-access', 'refresh_token': 'test-refresh',
        'scope': 'https://www.googleapis.com/auth/youtube', 'token_type': 'Bearer',
        'expires_in': 3600, 'expires_at': int(time.time()) + 3600}), encoding='utf-8')
    return lambda session: OfficialYouTube(path, session)


@pytest.mark.parametrize('status,reason,code', [
    (403, 'accessNotConfigured', 'youtube_api_disabled'),
    (403, 'SERVICE_DISABLED', 'youtube_api_disabled'),
    (403, 'quotaExceeded', 'google_rate_limit'),
    (429, 'unknown', 'google_rate_limit'),
    (401, 'unknown', 'authorization_expired'),
    (403, 'insufficientPermissions', 'permission_missing'),
    (404, 'playlistNotFound', 'resource_missing'),
    (400, 'unknown', 'google_request_rejected'),
])
def test_rejections_are_actionable_without_echoing_server_secrets(status, reason, code):
    with pytest.raises(RequestRejected) as caught:
        parse_response(Response({'error': {'message': 'SECRET_SERVER_DETAIL', 'errors': [{'reason': reason}]}}, status))
    assert caught.value.code == code
    assert 'SECRET_SERVER_DETAIL' not in str(caught.value)


@pytest.mark.parametrize('reason,code', [('conflict', 'playlist_conflict'), ('videoAlreadyInPlaylist', 'video_already_in_playlist')])
def test_conflict_reason_distinguishes_temporary_state_from_rejected_duplicate(reason, code):
    with pytest.raises(PlaylistConflict) as caught:
        parse_response(Response({'error': {'message': 'SECRET', 'errors': [{'reason': reason}]}}, 409))
    assert caught.value.code == code and 'SECRET' not in str(caught.value)


def test_real_channel_required_before_claiming_connected(destination):
    account = destination(Session(Response({'items': [{'snippet': {'title': 'Test account', 'customUrl': '@test'}}]})))
    assert account.account() == {'accountName': 'Test account', 'channelHandle': '@test'}
    assert account.session.calls[0][0] == 'GET'
    with pytest.raises(ConnectionIssue) as caught:
        destination(Session(Response({'items': []}))).account()
    assert caught.value.code == 'youtube_channel_missing'


def test_expired_access_is_refreshed_without_losing_refresh_token(destination):
    session = Session(Response({'access_token': 'new-access', 'expires_in': 3600, 'token_type': 'Bearer'}),
                      Response({'items': [{'snippet': {'title': 'Test'}}]}))
    account = destination(session)
    token = json.loads(account.auth_path.read_text(encoding='utf-8'))
    token['expires_at'] = 1
    account.auth_path.write_text(json.dumps(token), encoding='utf-8')
    account.account()
    saved = json.loads(account.auth_path.read_text(encoding='utf-8'))
    assert saved['refresh_token'] == 'test-refresh'
    assert saved['access_token'] == 'new-access' and saved['expires_at'] > time.time()
    assert session.calls[0][1] == 'https://oauth2.googleapis.com/token'
    assert session.calls[1][2]['headers']['Authorization'] == 'Bearer new-access'


def test_private_creation_and_each_duplicate_gets_its_own_position(destination):
    session = Session(Response({'id': 'PLtest'}), *[
        Response({'id': f'item-{i}', 'snippet': {'resourceId': {'videoId': 'aaaaaaaaaaa'}}}) for i in range(2)])
    account = destination(session)
    assert account.create('Title', '[musicalot:test]') == 'PLtest'
    for i in range(2):
        account.add('PLtest', ['aaaaaaaaaaa'], position=i)
    assert session.calls[0][2]['json']['status']['privacyStatus'] == 'private'
    additions = [call[2]['json']['snippet'] for call in session.calls[1:]]
    assert [row['position'] for row in additions] == [0, 1]
    assert all(row['resourceId'] == {'kind': 'youtube#video', 'videoId': 'aaaaaaaaaaa'} for row in additions)
    assert all(call[0] == 'POST' for call in session.calls)


def playlist_item(position, video='aaaaaaaaaaa'):
    return {'snippet': {'position': position}, 'contentDetails': {'videoId': video}}


def metadata(count):
    return Response({'items': [{'snippet': {'description': '[musicalot:test]'}, 'contentDetails': {'itemCount': count}}]})


def test_remote_pagination_preserves_all_occurrences_and_order(destination):
    session = Session(metadata(51),
        Response({'items': [playlist_item(i) for i in range(50)], 'nextPageToken': 'next'}),
        Response({'items': [playlist_item(50, 'bbbbbbbbbbb')]}))
    account = destination(session)
    tracks = account.playlist('PLtest')['tracks']
    assert len(tracks) == 51 and tracks[-1]['videoId'] == 'bbbbbbbbbbb'
    assert [row['videoId'] for row in tracks[:50]] == ['aaaaaaaaaaa'] * 50
    assert session.calls[-1][2]['params']['pageToken'] == 'next'


@pytest.mark.parametrize('count,items,code', [
    (2, [playlist_item(0)], 'playlist_count_changed'),
    (2, [playlist_item(1), playlist_item(0)], 'playlist_order_changed'),
])
def test_changed_remote_snapshot_cannot_be_used_for_resume(destination, count, items, code):
    with pytest.raises(ConnectionIssue) as caught:
        destination(Session(metadata(count), Response({'items': items}))).playlist('PLtest')
    assert caught.value.code == code


def test_repeated_cursor_does_not_loop_or_return_partial_library(destination):
    session = Session(Response({'items': [], 'nextPageToken': 'same'}), Response({'items': [], 'nextPageToken': 'same'}))
    with pytest.raises(ConnectionIssue) as caught:
        destination(session).library()
    assert caught.value.code == 'pagination_failed' and len(session.calls) == 2


@pytest.mark.parametrize('response', [requests.Timeout('SECRET_REQUEST_DETAIL'), Response({'error': {}}, 503)])
def test_uncertain_writes_are_never_automatically_repeated(destination, response):
    session = Session(response)
    with pytest.raises(ConnectionIssue) as caught:
        destination(session).add('PLtest', ['aaaaaaaaaaa'], position=0)
    assert not isinstance(caught.value, RequestRejected)
    assert 'SECRET_REQUEST_DETAIL' not in str(caught.value)
    assert len(session.calls) == 1


def test_missing_mutation_receipt_is_uncertain(destination):
    with pytest.raises(ConnectionIssue) as caught:
        destination(Session(Response({}))).create('Title', 'Marker')
    assert caught.value.code == 'creation_unconfirmed'


def test_read_can_retry_temporary_server_failure(destination):
    session = Session(Response({}, 503), Response({'items': [{'snippet': {'title': 'Test'}}]}))
    assert destination(session).account()['accountName'] == 'Test'
    assert len(session.calls) == 2
