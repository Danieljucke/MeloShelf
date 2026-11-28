"""Undo a saved review batch: the files go back to the review folder under their original names, through the same journaled
engine as the save, the saved identity is cleared, and the tags the save wrote are put back so the songs wait again.

Real temporary audio files, an isolated database, and independent filesystem checks.
"""
import hashlib
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from audio_fixtures import write_mp3
from meloshelf.domain.organize import REVIEW_FOLDER
from meloshelf.application import organize_api, organize_service
from meloshelf.application.jobs import JobService
from meloshelf.application.organize_service import OrganizeBusy, OrganizeService, UnknownReviewBatch
from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.match_store import MatchStore
from meloshelf.infrastructure.organizer import DestinationError, Organizer
from meloshelf.infrastructure.tag_writer import write_tags
from meloshelf.infrastructure.tags import read_tags
from test_organize_service import ScriptedRecognition

NAMES = [f'r{i}.mp3' for i in range(1, 8)]
REVIEW = REVIEW_FOLDER
ORGANIZED_FIRST = ('Artist One', 'Album One', 'First Song.mp3')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_world(tmp_path, tagger, prepare=None, room=None):
    source, dest = tmp_path / 'Music', tmp_path / 'Organized'
    for i, name in enumerate(NAMES):
        write_mp3(source / name, seed=40 + i)                     # untagged and unidentifiable: all land in review
    if prepare:
        prepare(source)                                          # tags a file must already have when it is scanned
    db = Database(tmp_path / 'lib.sqlite3')
    db.initialize()
    recognition = ScriptedRecognition(MatchStore(db), {})
    jobs = JobService(db, recognition_factory=lambda offline, should_cancel: recognition)
    room = room if room is not None else {'bytes': 10**12}          # free bytes on the organized drive, changeable by a test
    service = OrganizeService(db, jobs, tagger=tagger, free_space=lambda path: room['bytes'])
    first = service.run(str(source), str(dest))
    assert first['review'] == 7 and first['moved'] == 7
    return {'tmp': tmp_path, 'source': source, 'dest': dest, 'db': db, 'service': service, 'review': dest / REVIEW}


@pytest.fixture
def world(tmp_path):
    """No tagger: a save leaves the bytes of each file alone, so the undo can be checked byte for byte."""
    return build_world(tmp_path, tagger=None)


@pytest.fixture
def held(monkeypatch):
    """Keeps an organize run inside its move until the test lets it go, so a second request meets a run in progress."""
    state = {'hold': False, 'entered': threading.Event(), 'release': threading.Event()}
    real = Organizer.execute

    def execute(self, run_id, **kwargs):
        if state['hold']:
            state['entered'].set()
            state['release'].wait(30)
        return real(self, run_id, **kwargs)

    monkeypatch.setattr(Organizer, 'execute', execute)
    return state


def edit(world, name, title, artist, album=''):
    return {'path': str(world['review'] / name), 'title': title, 'artist': artist, 'album': album}


def save(world, rows):
    """Save one batch through the background path that the HTTP route uses; returns its batch id."""
    service = world['service']
    started = service.start_review([edit(world, *row) for row in rows])
    assert started['started'] is True
    service._thread.join(60)
    assert service.status()['batch']['batch_id'] == started['batch_id']
    return started['batch_id']


def resolve_many(world, rows):
    """The same save, sent as the page sends it: one POST to the route, which answers with the batch id."""
    server = SimpleNamespace(organizer=world['service'])
    status, body = organize_api.post(server, '/api/organize/resolve-many', {'items': [edit(world, *r) for r in rows]})
    assert status == 202 and body['started'] is True
    world['service']._thread.join(60)
    return body['batch_id']


def track(world, suffix):
    with world['db'].read() as db:
        row = db.execute('SELECT title, artist, album FROM tracks WHERE path LIKE ?', (f'%{suffix}',)).fetchone()
    return dict(row)


FIVE = [('r1.mp3', 'First Song', 'Artist One', 'Album One'), ('r2.mp3', 'Second Song', 'Artist One', 'Album One'),
        ('r3.mp3', 'Third Song', 'Artist Two', 'Album Two')]


def test_undo_puts_files_back_in_review_byte_identical(world):
    before = {name: sha(world['review'] / name) for name in ('r1.mp3', 'r2.mp3', 'r3.mp3')}
    batch = save(world, FIVE)
    assert not (world['review'] / 'r1.mp3').exists()
    result = world['service'].undo_review(batch)
    assert result == {'moved_back': 3, 'failed': 0, 'tags_kept': 0}
    for name, digest in before.items():
        assert sha(world['review'] / name) == digest
    organized = [p for p in world['dest'].rglob('*.mp3') if REVIEW not in p.parts]
    assert organized == [], 'nothing is left in the organized folders'


def test_undo_clears_the_saved_identity_and_the_saved_database_tags_so_the_song_waits_again(world):
    batch = save(world, FIVE[:1])
    organized = str(world['dest'] / 'Artist One' / 'Album One' / 'First Song.mp3')
    assert organized in world['service']._manual(None), 'the save keeps the identity with the file it moved'
    assert track(world, 'First Song.mp3')['artist'] == 'Artist One', 'the save wrote the corrected artist'
    assert world['service'].undo_review(batch) == {'moved_back': 1, 'failed': 0, 'tags_kept': 0}
    assert world['service']._manual(None) == {}, 'nothing of the identity is left behind'
    assert track(world, 'r1.mp3') == {'title': '', 'artist': '', 'album': ''}, 'the database tags are the pre-save ones'
    waiting = [e for e in world['service'].decisions(str(world['review'])) if e['name'] == 'r1.mp3']
    assert len(waiting) == 1 and waiting[0]['decision'].status == 'review'


def test_undo_skips_a_file_that_moved_since_and_restores_the_rest(world):
    batch = save(world, FIVE)
    changed = world['dest'] / 'Artist One' / 'Album One' / 'First Song.mp3'
    with open(changed, 'ab') as handle:
        handle.write(b'changed after the save')
    result = world['service'].undo_review(batch)
    assert result == {'moved_back': 2, 'failed': 1, 'tags_kept': 0}
    assert changed.is_file(), 'the changed file is left alone where it is'
    assert (world['review'] / 'r2.mp3').is_file() and (world['review'] / 'r3.mp3').is_file()
    assert not (world['review'] / 'r1.mp3').exists()


def test_an_organized_file_deleted_before_the_undo_is_failed_and_the_rest_come_back(world):
    batch = save(world, FIVE)
    (world['dest'] / 'Artist One' / 'Album One' / 'Second Song.mp3').unlink()
    assert world['service'].undo_review(batch) == {'moved_back': 2, 'failed': 1, 'tags_kept': 0}
    names = sorted(p.name for p in world['review'].iterdir())
    assert 'r1.mp3' in names and 'r3.mp3' in names and 'r2.mp3' not in names


def test_undo_twice_moves_nothing_the_second_time(world):
    batch = save(world, FIVE)
    assert world['service'].undo_review(batch) == {'moved_back': 3, 'failed': 0, 'tags_kept': 0}
    assert world['service'].undo_review(batch) == {'moved_back': 0, 'failed': 0, 'tags_kept': 0}
    assert sorted(p.name for p in world['review'].iterdir()) == sorted(NAMES)


def test_undo_reverses_both_batches_of_a_split_quick_fix(world):
    first = resolve_many(world, FIVE[:2])
    second = resolve_many(world, FIVE[2:3] + [('r4.mp3', 'Fourth Song', 'Artist Three', '')])
    assert first != second
    server = SimpleNamespace(organizer=world['service'])
    assert organize_api.post(server, '/api/organize/review/undo', {'batch_id': first}) == (200, {'moved_back': 2, 'failed': 0, 'tags_kept': 0})
    assert organize_api.post(server, '/api/organize/review/undo', {'batch_id': second}) == (200, {'moved_back': 2, 'failed': 0, 'tags_kept': 0})
    assert sorted(p.name for p in world['review'].iterdir()) == sorted(NAMES)


def test_undo_of_a_tagged_save_puts_the_pre_save_tags_back_and_the_song_waits_again(tmp_path):
    world = build_world(tmp_path, tagger=write_tags)
    batch = save(world, FIVE[:1])
    assert read_tags(world['dest'] / 'Artist One' / 'Album One' / 'First Song.mp3')['artist'] == 'Artist One'
    assert world['service'].undo_review(batch) == {'moved_back': 1, 'failed': 0, 'tags_kept': 0}
    back = world['review'] / 'r1.mp3'
    assert back.is_file()
    tags = read_tags(back)
    assert tags.get('title', '') == '' and tags.get('artist', '') == '' and tags.get('album', '') == ''
    waiting = [e for e in world['service'].decisions(str(world['review'])) if e['name'] == 'r1.mp3']
    assert len(waiting) == 1 and waiting[0]['decision'].status == 'review'


def test_undo_restores_the_file_title_the_save_overwrote(tmp_path):
    world = build_world(tmp_path, tagger=write_tags, prepare=lambda source: write_tags(str(source / 'r1.mp3'), {'title': 'Song X'}))
    assert track(world, 'r1.mp3')['title'] == 'Song X', 'the file already had a title before it was scanned'
    batch = save(world, FIVE[:1])
    assert read_tags(world['dest'] / 'Artist One' / 'Album One' / 'First Song.mp3')['title'] == 'First Song'
    assert world['service'].undo_review(batch) == {'moved_back': 1, 'failed': 0, 'tags_kept': 0}
    tags = read_tags(world['review'] / 'r1.mp3')
    assert tags.get('title') == 'Song X' and tags.get('artist', '') == '' and tags.get('album', '') == ''
    waiting = [e for e in world['service'].decisions(str(world['review'])) if e['name'] == 'r1.mp3']
    assert len(waiting) == 1 and waiting[0]['decision'].status == 'review'


def test_a_save_is_refused_while_an_undo_runs_and_an_undo_is_refused_while_a_save_runs(world, held):
    # undo refused while a save is moving files
    held['hold'] = True
    started = world['service'].start_review([edit(world, *FIVE[0])])
    assert held['entered'].wait(30)
    assert world['service'].busy() is True
    with pytest.raises(OrganizeBusy):
        world['service'].undo_review(started['batch_id'])
    server = SimpleNamespace(organizer=world['service'])
    status, body = organize_api.post(server, '/api/organize/review/undo', {'batch_id': started['batch_id']})
    assert status == 409 and body['code'] == 'organize_running'
    assert world['service'].start_review([edit(world, *FIVE[1])]) == {'started': False, 'code': 'organize_running'}
    held['release'].set()
    world['service']._thread.join(60)
    assert world['service'].undo_review(started['batch_id']) == {'moved_back': 1, 'failed': 0, 'tags_kept': 0}


def test_a_save_and_an_organize_run_are_refused_while_an_undo_runs(world, held):
    batch = save(world, FIVE[:1])
    held['hold'] = True
    result = {}
    undo = threading.Thread(target=lambda: result.update(world['service'].undo_review(batch)))
    undo.start()
    assert held['entered'].wait(30)
    assert world['service'].start_review([edit(world, *FIVE[1])]) == {'started': False, 'code': 'organize_running'}
    assert world['service'].start(str(world['source']), str(world['dest'])) == {'started': False, 'code': 'organize_running'}
    held['release'].set()
    undo.join(60)
    assert result == {'moved_back': 1, 'failed': 0, 'tags_kept': 0}


def test_unknown_batch_is_404(world):
    with pytest.raises(UnknownReviewBatch):
        world['service'].undo_review('no-such-batch')
    server = SimpleNamespace(organizer=world['service'])
    status, body = organize_api.post(server, '/api/organize/review/undo', {'batch_id': 'no-such-batch'})
    assert status == 404 and body['code'] == 'review_batch_unknown'


def test_an_unexpected_key_error_is_not_reported_as_an_unknown_batch(world, monkeypatch):
    def broken(batch_id):
        raise KeyError('something else')
    monkeypatch.setattr(world['service'], 'undo_review', broken)
    server = SimpleNamespace(organizer=world['service'])
    with pytest.raises(KeyError):
        organize_api.post(server, '/api/organize/review/undo', {'batch_id': 'anything'})


def test_a_restore_that_fails_leaves_that_file_organized_with_its_saved_tags(tmp_path, monkeypatch):
    world = build_world(tmp_path, tagger=write_tags)
    batch = save(world, FIVE)
    real = organize_service.restore_tags

    def failing(path, values):
        if Path(path).name.startswith('r2'):                 # the copy of the second file only
            raise RuntimeError('the disk refused the write')
        return real(path, values)

    monkeypatch.setattr(organize_service, 'restore_tags', failing)
    assert world['service'].undo_review(batch) == {'moved_back': 2, 'failed': 1, 'tags_kept': 0}
    organized = world['dest'] / 'Artist One' / 'Album One' / 'Second Song.mp3'
    assert organized.is_file(), 'the failed file is still at its organized place'
    tags = read_tags(organized)
    assert tags.get('title') == 'Second Song' and tags.get('artist') == 'Artist One' and tags.get('album') == 'Album One'
    names = sorted(p.name for p in world['review'].iterdir())
    assert 'r1.mp3' in names and 'r3.mp3' in names and 'r2.mp3' not in names
    assert not [n for n in names if n.startswith('r2')], 'no stray copy is left in review'
    assert track(world, 'Second Song.mp3')['title'] == 'Second Song', 'the database still shows the saved song'


def test_a_file_whose_tags_could_not_be_read_before_the_save_keeps_its_current_tags(tmp_path, monkeypatch):
    world = build_world(tmp_path, tagger=write_tags)
    real = organize_service.read_tags_or_none
    monkeypatch.setattr(organize_service, 'read_tags_or_none',
                        lambda path: None if str(path).endswith('r2.mp3') else real(path))
    batch = save(world, FIVE)
    assert world['service'].undo_review(batch) == {'moved_back': 3, 'failed': 0, 'tags_kept': 1}
    kept = read_tags(world['review'] / 'r2.mp3')
    assert kept.get('title') == 'Second Song' and kept.get('artist') == 'Artist One', 'an unknown baseline is never rewritten'
    restored = read_tags(world['review'] / 'r1.mp3')
    assert restored.get('title', '') == '' and restored.get('artist', '') == '', 'a known baseline is restored as before'


def test_the_undo_route_answers_200_with_the_result(world):
    batch = save(world, FIVE[:1])
    server = SimpleNamespace(organizer=world['service'])
    status, body = organize_api.post(server, '/api/organize/review/undo', {'batch_id': batch})
    assert status == 200 and body == {'moved_back': 1, 'failed': 0, 'tags_kept': 0}


def _journal_rows(world):
    with world['db'].read() as db:
        return db.execute('SELECT COUNT(*) AS n FROM organize_runs').fetchone()['n']


def test_an_undo_without_room_is_refused_before_anything_moves_and_stays_undoable(tmp_path):
    room = {'bytes': 10**12}
    world = build_world(tmp_path, tagger=write_tags, room=room)
    batch = save(world, FIVE)
    runs_before = _journal_rows(world)
    room['bytes'] = 0
    with pytest.raises(DestinationError) as refused:
        world['service'].undo_review(batch)
    assert refused.value.code == 'not_enough_space'
    organized = [world['dest'] / 'Artist One' / 'Album One' / 'First Song.mp3', world['dest'] / 'Artist One' / 'Album One' / 'Second Song.mp3',
                 world['dest'] / 'Artist Two' / 'Album Two' / 'Third Song.mp3']
    assert all(p.is_file() for p in organized), 'nothing moved'
    assert _journal_rows(world) == runs_before, 'no undo run was left journaled'
    assert world['service'].store.get_setting(f'review_batch:{batch}')['undone'] is False, 'the batch is still undoable'
    room['bytes'] = 10**12
    assert world['service'].undo_review(batch) == {'moved_back': 3, 'failed': 0, 'tags_kept': 0}
    assert sorted(p.name for p in world['review'].iterdir()) == sorted(NAMES)


def test_the_undo_route_answers_409_not_enough_space_and_then_200_once_room_is_back(tmp_path):
    room = {'bytes': 10**12}
    world = build_world(tmp_path, tagger=write_tags, room=room)
    batch = save(world, FIVE[:1])
    server = SimpleNamespace(organizer=world['service'])
    room['bytes'] = 0
    status, body = organize_api.post(server, '/api/organize/review/undo', {'batch_id': batch})
    assert status == 409 and body['code'] == 'not_enough_space'
    room['bytes'] = 10**12
    status, body = organize_api.post(server, '/api/organize/review/undo', {'batch_id': batch})
    assert status == 200 and body == {'moved_back': 1, 'failed': 0, 'tags_kept': 0}
