"""Needs Review over the API: origin folders, generic-name suggestions, groups, counts and dismissal.

Real temporary audio files and an isolated database; the files on disk must stay byte-identical.
"""
import hashlib
import os
from types import SimpleNamespace

import pytest

from audio_fixtures import write_mp3
from meloshelf.application import organize_api
from meloshelf.infrastructure.match_store import MatchStore
from test_review_batch import REVIEW, build

NAMES = [f'r{i}.mp3' for i in range(1, 8)]


class FakeArt:
    def lookup(self, *args, **kwargs):
        return {'state': 'missing'}


class RaisingArt:
    def lookup(self, *args, **kwargs):
        raise AssertionError('the review list must not look up album covers')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def server_for(db, service):
    return SimpleNamespace(organizer=service, store=MatchStore(db), album_art=FakeArt())


@pytest.fixture
def world(tmp_path):
    source, dest = tmp_path / 'Music', tmp_path / 'Organized'
    for i, name in enumerate(NAMES):
        write_mp3(source / name, seed=40 + i)
    db, service = build(tmp_path)
    first = service.run(str(source), str(dest))
    assert first['review'] == 7
    return {'source': source, 'dest': dest, 'review': dest / REVIEW, 'server': server_for(db, service)}


def test_review_items_carry_their_origin_folder(tmp_path):
    source, dest = tmp_path / 'Music', tmp_path / 'Organized'
    write_mp3(source / 'Mixtape Dump' / 'r1.mp3', seed=1)
    write_mp3(source / 'loose.mp3', seed=2)
    db, service = build(tmp_path)
    report = service.run(str(source), str(dest))
    assert report['review'] == 2
    items = {i['name']: i for i in organize_api.review_items(server_for(db, service))}
    assert items['r1.mp3']['origin_folder'] == 'Mixtape Dump'
    assert items['loose.mp3']['origin_folder'] == ''


def test_generic_file_names_get_no_filename_suggestion(tmp_path):
    source, dest = tmp_path / 'Music', tmp_path / 'Organized'
    write_mp3(source / 'AUD-20240101-WA0003.mp3', seed=3)
    db, service = build(tmp_path)
    service.run(str(source), str(dest))
    items = organize_api.review_items(server_for(db, service))
    assert len(items) == 1
    assert [c for c in items[0]['candidates'] if c['source'] == 'filename'] == []


def test_review_response_has_groups_and_counts(world):
    status, body = organize_api.get(world['server'], '/api/organize/review', {})
    assert status == 200
    assert set(body) == {'items', 'groups', 'counts', 'name_check', 'rejected_suggestions'}
    assert isinstance(body['groups'], list)
    assert body['counts'] == {'waiting': 7, 'dismissed': 0}
    assert all(i['dismissed'] is False and i['origin_folder'] == '' for i in body['items'])


def test_dismiss_then_undo_changes_only_counts(world):
    review = world['review']
    before = {n: sha(review / n) for n in NAMES}
    paths = [str(review / 'r1.mp3'), str(review / 'r2.mp3')]
    status, body = organize_api.post(world['server'], '/api/organize/review/dismiss', {'paths': paths})
    assert status == 200 and body == {'counts': {'waiting': 5, 'dismissed': 2}}
    _, review_body = organize_api.get(world['server'], '/api/organize/review', {})
    assert sorted(i['name'] for i in review_body['items'] if i['dismissed']) == ['r1.mp3', 'r2.mp3']
    assert review_body['counts'] == {'waiting': 5, 'dismissed': 2}
    status, body = organize_api.post(world['server'], '/api/organize/review/dismiss', {'paths': paths, 'undo': True})
    assert status == 200 and body == {'counts': {'waiting': 7, 'dismissed': 0}}
    assert {n: sha(review / n) for n in NAMES} == before, 'dismissing changes no file'


def test_the_review_list_does_not_look_up_album_covers(tmp_path):
    source, dest = tmp_path / 'Music', tmp_path / 'Organized'
    write_mp3(source / 'Tagged.mp3', seed=70, tags={'title': 'First Song', 'artist': 'Artist One', 'album': 'Album One'})
    write_mp3(source / 'r1.mp3', seed=71)
    db, service = build(tmp_path)
    service.run(str(source), str(dest))
    organized = [e for e in service._organizer().known_outputs(str(dest)).values() if e['kind'] == 'organize']
    assert len(organized) == 1, 'the destination must hold an organized album, or the old path never looks up covers'
    server = server_for(db, service)
    server.album_art = RaisingArt()
    status, body = organize_api.get(server, '/api/organize/review', {})
    assert status == 200 and body['counts'] == {'waiting': 1, 'dismissed': 0}


def test_dismissals_survive_a_missing_review_folder(world):
    review = world['review']
    paths = [str(review / 'r1.mp3'), str(review / 'r2.mp3')]
    assert organize_api.post(world['server'], '/api/organize/review/dismiss', {'paths': paths})[0] == 200
    moved = review.with_name('moved away')
    os.rename(review, moved)
    try:
        status, body = organize_api.post(world['server'], '/api/organize/review/dismiss',
                                         {'paths': [str(review / 'r3.mp3')]})
        assert status == 409 and body['code'] == 'nothing_organized_yet'
    finally:
        os.rename(moved, review)
    assert len(world['server'].store.get_setting('review_dismissed', [])) == 2, 'the saved choices were not pruned'
    _, body = organize_api.get(world['server'], '/api/organize/review', {})
    assert body['counts'] == {'waiting': 5, 'dismissed': 2}


def test_dismissing_a_path_that_is_not_in_review_is_ignored(world):
    status, body = organize_api.post(world['server'], '/api/organize/review/dismiss',
                                     {'paths': [str(world['source'] / 'elsewhere.mp3')]})
    assert status == 200 and body == {'counts': {'waiting': 7, 'dismissed': 0}}
    assert world['server'].store.get_setting('review_dismissed', []) == []


@pytest.mark.parametrize('payload', [{}, {'paths': []}, {'paths': ['x'] * 5001}, {'paths': [5]}, {'paths': 'r1.mp3'}])
def test_dismiss_rejects_a_missing_or_oversized_path_list(world, payload):
    status, body = organize_api.post(world['server'], '/api/organize/review/dismiss', payload)
    assert status == 400 and body['code'] == 'paths_required'


def test_leaving_more_than_5000_waiting_songs_goes_through_in_chunks_of_500(world):
    """The page sends the songs it leaves in chunks of 500; every chunk is accepted however many songs wait."""
    waiting = [str(world['review'] / f'waiting {i:05d}.mp3') for i in range(5001)]
    for start in range(0, len(waiting), 500):
        status, body = organize_api.post(world['server'], '/api/organize/review/dismiss',
                                         {'paths': waiting[start:start + 500]})
        assert status == 200, (start, body)
    status, body = organize_api.post(world['server'], '/api/organize/review/dismiss', {'paths': waiting})
    assert status == 400 and body['code'] == 'paths_required', 'one request of 5001 is still refused'
