"""Fault-injection unit tests. Real network evidence is documented separately."""
from pathlib import Path

import pytest

from musicalot.files import Playlist, Track, save_playlist
from musicalot.importer import Importer
from musicalot.store import Store
from musicalot.google_api import ConnectionIssue, PlaylistConflict, RequestRejected


class Catalog:
    """Deterministic in-memory remote for exercising otherwise destructive failure cases."""
    def __init__(self):
        self.videos, self.description = [], ''
        self.created, self.calls = 0, 0
        self.fail_add = False
        self.fail_create = False

    def search(self, track):
        return [{'videoId': 'aaaaaaaaaaa', 'title': track.title, 'artists': [{'name': 'Artist'}], 'duration_seconds': 200, 'album': {'name': 'Album'}, 'videoType': 'MUSIC_VIDEO_TYPE_ATV'}]

    def create(self, title, description):
        self.description = description
        self.title = title
        self.created += 1
        if self.fail_create:
            raise TimeoutError()
        return 'PLexample'

    def add(self, playlist_id, videos):
        self.calls += 1
        self.videos.extend(videos)
        if self.fail_add:
            raise TimeoutError()

    def playlist(self, identity):
        return {'tracks': [{'videoId': v} for v in self.videos], 'description': self.description}

    def library(self):
        return [{'playlistId': 'PLexample', 'title': self.title}]


def setup(tmp_path, n=2):
    source = Playlist('Sample', [Track(i, 'Song', ['Artist'], 'Album', 200000) for i in range(1, n+1)])
    _, path = save_playlist(source, tmp_path / 'source')
    catalog = Catalog()
    importer = Importer(Store(tmp_path / 'data'), catalog)
    report = importer.prepare(path)
    return importer, catalog, report['id'], path


def test_dry_run_and_explicit_authorization(tmp_path):
    importer, catalog, job, _ = setup(tmp_path)
    assert catalog.created == 0
    with pytest.raises(ValueError, match='confirmação'):
        importer.apply(job)
    assert catalog.created == 0


def test_cancelled_queued_import_does_not_create_a_playlist(tmp_path):
    importer,catalog,job,_=setup(tmp_path)
    importer.cancelled=lambda:True
    assert importer.apply(job,confirmed=True)['stage']=='paused'
    assert catalog.created==0 and catalog.calls==0


def test_preserves_duplicates_and_rerun_is_noop(tmp_path):
    importer, catalog, job, _ = setup(tmp_path)
    assert importer.apply(job, confirmed=True)['added'] == 2
    importer.apply(job, confirmed=True)
    assert catalog.created == 1 and catalog.calls == 1
    assert catalog.videos == ['aaaaaaaaaaa', 'aaaaaaaaaaa']


def test_lost_add_response_reconciles_without_duplicating(tmp_path):
    importer, catalog, job, _ = setup(tmp_path, n=30)
    catalog.fail_add = True
    with pytest.raises(TimeoutError):
        importer.apply(job, confirmed=True)
    assert len(catalog.videos) == 25
    catalog.fail_add = False
    assert importer.apply(job, confirmed=True)['added'] == 30
    assert len(catalog.videos) == 30 and catalog.calls == 2


def test_unconfirmed_empty_batch_is_not_retried_blindly(tmp_path):
    importer, catalog, job, _ = setup(tmp_path)
    def failure(*args):
        raise TimeoutError()
    catalog.add = failure
    with pytest.raises(TimeoutError):
        importer.apply(job, confirmed=True)
    with pytest.raises(ValueError, match='incerta'):
        importer.apply(job, confirmed=True)
    assert catalog.videos == []


def test_lost_create_response_recovers_unique_marker(tmp_path):
    importer, catalog, job, _ = setup(tmp_path)
    catalog.fail_create = True
    with pytest.raises(TimeoutError):
        importer.apply(job, confirmed=True)
    catalog.fail_create = False
    importer.apply(job, confirmed=True)
    assert catalog.created == 1


def test_remote_edit_stops_import(tmp_path):
    importer, catalog, job, _ = setup(tmp_path)
    original = catalog.create
    def create(*args):
        result = original(*args)
        catalog.videos.append('unexpected')
        return result
    catalog.create = create
    with pytest.raises(ValueError, match='diverge'):
        importer.apply(job, confirmed=True)
    assert catalog.calls == 0


def test_resume_search_preserves_decisions(tmp_path):
    importer, catalog, job, path = setup(tmp_path)
    importer.review(job, 1, skip=True)
    second = Importer(importer.store, catalog).prepare(path)
    assert second['id'] == job and second['skipped'] == 1
    importer.apply(job, confirmed=True)
    assert len(catalog.videos) == 1


def test_resume_does_not_replace_explicitly_skipped_search_error(tmp_path):
    importer, catalog, job, path = setup(tmp_path)
    row = importer.rows(job)[0]
    row.update(status='error', decision=None, selected_video_id=None, candidates=[])
    importer.store.put('tracks:'+job, '000000001', row)
    importer.review(job, 1, skip=True)
    resumed = importer.prepare(path)
    assert resumed['skipped'] == 1
    assert importer.rows(job)[0]['decision'] == 'skip'


def test_pending_review_blocks_creation(tmp_path):
    importer, catalog, job, _ = setup(tmp_path)
    row = importer.rows(job)[0]
    row.update(status='doubtful', decision=None, selected_video_id=None)
    importer.store.put('tracks:'+job, '000000001', row)
    with pytest.raises(ValueError, match='pendentes'):
        importer.apply(job, confirmed=True)
    assert catalog.created == 0


def test_cancel_and_resume_search(tmp_path):
    importer, catalog, job, path = setup(tmp_path)
    source = Playlist('Other', [Track(i, 'Song', ['Artist'], 'Album', 200000) for i in range(1, 6)])
    _, other = save_playlist(source, tmp_path / 'other')
    paused = Importer(importer.store, catalog, cancelled=lambda: True).prepare(other)
    assert paused['stage'] == 'paused' and paused['searched'] == 0
    assert importer.prepare(other)['searched'] == 5


def test_partial_batch_is_not_repeated(tmp_path):
    importer, catalog, job, _ = setup(tmp_path, n=5)
    def partial(playlist_id, videos):
        catalog.videos.extend(videos[:2])
        raise TimeoutError()
    catalog.add = partial
    with pytest.raises(TimeoutError):
        importer.apply(job, confirmed=True)
    with pytest.raises(ValueError, match='parcial'):
        importer.apply(job, confirmed=True, retry_uncertain=True)
    assert len(catalog.videos) == 2


def test_nested_lock_prevents_concurrent_operation(tmp_path):
    store = Store(tmp_path / 'data')
    with store.lock('same-job'):
        with pytest.raises(ValueError, match='execução'):
            with store.lock('same-job'):
                pytest.fail('Concurrent lock unexpectedly acquired')


def test_lock_rejects_path_traversal(tmp_path):
    store = Store(tmp_path / 'data')
    with pytest.raises(ValueError, match='inválido'):
        with store.lock('../outside'):
            pytest.fail('Invalid lock path accepted')


def test_reclassify_saved_results_preserves_job_identity_and_manual_choices(tmp_path):
    importer, catalog, job_id, path = setup(tmp_path, n=3)
    job = importer.job(job_id)
    job.pop('match_policy', None)
    importer.store.put('imports', job_id, job)
    first = importer.rows(job_id)[0]
    first.update(status='doubtful', confidence=.69, decision=None, selected_video_id=None)
    first['candidates'][0]['confidence'] = .69
    importer.store.put('tracks:'+job_id, '000000001', first)
    importer.review(job_id, 2, video_id='aaaaaaaaaaa')
    importer.review(job_id, 3, skip=True)
    class Offline:
        def search(self, *args):
            pytest.fail('Reclassification must not search the network')
    importer.youtube = Offline()
    report = importer.reclassify(job_id)
    assert report['id'] == job_id and report['pending'] == 0
    assert [r['decision'] for r in importer.rows(job_id)] == ['automatic', 'manual', 'skip']
    assert importer.prepare(path)['id'] == job_id


def test_reclassification_does_not_change_a_started_destination_playlist(tmp_path):
    importer, catalog, job_id, _ = setup(tmp_path)
    job = importer.job(job_id)
    job.update(playlist_id='PLexisting', stage='adding', match_policy='old-policy')
    importer.store.put('imports', job_id, job)
    before = importer.rows(job_id)
    importer.reclassify(job_id)
    assert importer.rows(job_id) == before
    assert importer.job(job_id)['match_policy'] == 'old-policy'


def test_reclassification_keeps_exactly_fifty_percent_pending(tmp_path):
    importer, catalog, job_id, _ = setup(tmp_path)
    job = importer.job(job_id)
    job.pop('match_policy', None)
    importer.store.put('imports', job_id, job)
    row = importer.rows(job_id)[0]
    row['candidates'][0]['confidence'] = .5
    importer.store.put('tracks:'+job_id, '000000001', row)
    report = importer.reclassify(job_id)
    assert report['pending'] == 1
    assert importer.rows(job_id)[0]['selected_video_id'] is None


def test_quota_pause_resumes_each_occurrence_without_duplicates(tmp_path):
    importer, catalog, job, _ = setup(tmp_path, n=3)
    catalog.batch_size, catalog.explicit_positions = 1, True
    positions = []
    def add(playlist_id, videos, position):
        if position == 1 and len(positions) == 1:
            positions.append('rejected')
            raise RequestRejected('google_rate_limit', 'Cota esgotada; retome depois.')
        positions.append(position)
        assert position == len(catalog.videos)
        catalog.videos.extend(videos)
    catalog.add = add
    paused = importer.apply(job, confirmed=True)
    assert paused['stage'] == 'paused' and paused['added'] == 1
    assert paused['pending_batch'] is None and paused['error_code'] == 'google_rate_limit'
    assert importer.apply(job, confirmed=True)['stage'] == 'complete'
    assert catalog.created == 1 and catalog.videos == ['aaaaaaaaaaa'] * 3
    assert positions == [0, 'rejected', 1, 2]


def test_definitive_creation_rejection_allows_safe_retry(tmp_path):
    importer, catalog, job, _ = setup(tmp_path)
    create = catalog.create
    def reject(*args):
        raise RequestRejected('google_rate_limit', 'Cota esgotada.')
    catalog.create = reject
    paused = importer.apply(job, confirmed=True)
    assert paused['stage'] == 'paused' and paused['playlist_id'] is None
    assert catalog.created == 0
    catalog.create = create
    assert importer.apply(job, confirmed=True)['stage'] == 'complete'
    assert catalog.created == 1


def test_lost_single_item_response_is_reconciled_without_repeating_duplicate(tmp_path):
    importer, catalog, job, _ = setup(tmp_path, n=2)
    catalog.batch_size, catalog.explicit_positions = 1, True
    positions = []
    def add(playlist_id, videos, position):
        positions.append(position)
        catalog.videos.extend(videos)
        if position == 0:
            raise TimeoutError()
    catalog.add = add
    with pytest.raises(TimeoutError):
        importer.apply(job, confirmed=True)
    assert importer.job(job)['pending_batch'] == ['aaaaaaaaaaa']
    assert importer.apply(job, confirmed=True)['added'] == 2
    assert positions == [0, 1] and catalog.videos == ['aaaaaaaaaaa'] * 2


def test_temporary_conflict_rechecks_exact_prefix_before_retry(tmp_path, monkeypatch):
    importer, catalog, job, _ = setup(tmp_path, n=2)
    catalog.batch_size, catalog.explicit_positions = 1, True
    events, waits = [], []
    monkeypatch.setattr('time.sleep', waits.append)
    original_read = catalog.playlist
    def read(identity):
        events.append(('read', len(catalog.videos)))
        return original_read(identity)
    attempts = []
    def add(playlist_id, videos, position):
        events.append(('write', position))
        attempts.append(position)
        if len(attempts) == 2:
            raise PlaylistConflict('playlist_conflict', 'Conflito temporário')
        catalog.videos.extend(videos)
    catalog.playlist, catalog.add = read, add
    assert importer.apply(job, confirmed=True)['stage'] == 'complete'
    assert attempts == [0, 1, 1] and waits == [1]
    assert events == [('read', 0), ('write', 0), ('write', 1), ('read', 1), ('write', 1), ('read', 2)]
    assert catalog.videos == ['aaaaaaaaaaa'] * 2


def test_conflict_with_exact_occurrence_already_applied_does_not_repeat(tmp_path):
    importer, catalog, job, _ = setup(tmp_path, n=1)
    def add(playlist_id, videos):
        catalog.calls += 1
        catalog.videos.extend(videos)
        raise PlaylistConflict('playlist_conflict', 'Conflito')
    catalog.add = add
    assert importer.apply(job, confirmed=True)['added'] == 1
    assert catalog.calls == 1 and len(catalog.videos) == 1


def test_persistent_conflict_has_bounded_retries_and_remains_resumable(tmp_path, monkeypatch):
    importer, catalog, job, _ = setup(tmp_path, n=1)
    waits = []
    monkeypatch.setattr('time.sleep', waits.append)
    def add(playlist_id, videos):
        catalog.calls += 1
        raise PlaylistConflict('playlist_conflict', 'Conflito')
    catalog.add = add
    report = importer.apply(job, confirmed=True)
    assert report['stage'] == 'paused' and report['added'] == 0
    assert report['pending_batch'] is None and report['error_code'] == 'playlist_conflict'
    assert catalog.calls == 4 and waits == [1, 2, 4]
    catalog.add = lambda playlist_id, videos: catalog.videos.extend(videos)
    assert importer.apply(job, confirmed=True)['stage'] == 'complete'
    assert catalog.created == 1


def test_duplicate_conflict_does_not_silently_remove_a_source_occurrence(tmp_path):
    importer, catalog, job, _ = setup(tmp_path, n=2)
    catalog.batch_size = 1
    def add(playlist_id, videos):
        catalog.calls += 1
        if catalog.videos:
            raise PlaylistConflict('video_already_in_playlist', 'Repetição recusada')
        catalog.videos.extend(videos)
    catalog.add = add
    report = importer.apply(job, confirmed=True)
    assert report['stage'] == 'paused' and report['added'] == 1 and report['skipped'] == 0
    assert report['error_code'] == 'video_already_in_playlist' and catalog.calls == 2


def test_conflict_with_divergent_remote_sequence_never_retries(tmp_path):
    importer, catalog, job, _ = setup(tmp_path, n=1)
    def add(playlist_id, videos):
        catalog.calls += 1
        catalog.videos.append('external-video')
        raise PlaylistConflict('playlist_conflict', 'Conflito')
    catalog.add = add
    with pytest.raises(ConnectionIssue, match='divergiu'):
        importer.apply(job, confirmed=True)
    report = importer.report(job)
    assert report['stage'] == 'uncertain' and report['pending_batch'] == ['aaaaaaaaaaa']
    assert report['added'] == 0 and catalog.calls == 1


def test_resume_clears_old_rejection_message_before_new_additions(tmp_path):
    importer, catalog, job, _ = setup(tmp_path, n=1)
    state = importer.job(job)
    importer.update(state, stage='paused', error='Old conflict', error_code='playlist_conflict')
    def add(playlist_id, videos):
        current = importer.job(job)
        assert current['error'] is None and current['error_code'] is None
        catalog.videos.extend(videos)
    catalog.add = add
    assert importer.apply(job, confirmed=True)['stage'] == 'complete'
