"""Undo a saved review batch: the files go back to the review folder under their original names, through the same journaled
engine as the save, and the saved identity is cleared so the songs wait again.

Real temporary audio files, an isolated database, and independent filesystem checks.
"""
import hashlib
from types import SimpleNamespace

import pytest

from audio_fixtures import write_mp3
from meloshelf.application import organize_api
from meloshelf.application.jobs import JobService
from meloshelf.application.organize_service import OrganizeService
from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.match_store import MatchStore
from meloshelf.infrastructure.tag_writer import write_tags
from test_organize_service import ScriptedRecognition

NAMES = [f'r{i}.mp3' for i in range(1, 8)]
REVIEW = 'À vérifier'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_world(tmp_path, tagger):
    source, dest = tmp_path / 'Music', tmp_path / 'Organized'
    for i, name in enumerate(NAMES):
        write_mp3(source / name, seed=40 + i)                     # untagged and unidentifiable: all land in review
    db = Database(tmp_path / 'lib.sqlite3')
    db.initialize()
    recognition = ScriptedRecognition(MatchStore(db), {})
    jobs = JobService(db, recognition_factory=lambda offline, should_cancel: recognition)
    service = OrganizeService(db, jobs, tagger=tagger, free_space=lambda path: 10**12)
    first = service.run(str(source), str(dest))
    assert first['review'] == 7 and first['moved'] == 7
    return {'tmp': tmp_path, 'source': source, 'dest': dest, 'db': db, 'service': service, 'review': dest / REVIEW}


@pytest.fixture
def world(tmp_path):
    """No tagger: a save leaves the bytes of each file alone, so the undo can be checked byte for byte."""
    return build_world(tmp_path, tagger=None)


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


FIVE = [('r1.mp3', 'First Song', 'Artist One', 'Album One'), ('r2.mp3', 'Second Song', 'Artist One', 'Album One'),
        ('r3.mp3', 'Third Song', 'Artist Two', 'Album Two')]


def test_undo_puts_files_back_in_review_byte_identical(world):
    before = {name: sha(world['review'] / name) for name in ('r1.mp3', 'r2.mp3', 'r3.mp3')}
    batch = save(world, FIVE)
    assert not (world['review'] / 'r1.mp3').exists()
    result = world['service'].undo_review(batch)
    assert result == {'moved_back': 3, 'failed': 0}
    for name, digest in before.items():
        assert sha(world['review'] / name) == digest
    organized = [p for p in world['dest'].rglob('*.mp3') if REVIEW not in p.parts]
    assert organized == [], 'nothing is left in the organized folders'


def test_undo_clears_the_saved_identity_so_the_song_waits_again(world):
    batch = save(world, FIVE[:1])
    organized = str(world['dest'] / 'Artist One' / 'Album One' / 'First Song.mp3')
    assert organized in world['service']._manual(None), 'the save keeps the identity with the file it moved'
    assert world['service'].undo_review(batch) == {'moved_back': 1, 'failed': 0}
    assert world['service']._manual(None) == {}, 'nothing of the identity is left behind'
    waiting = [e for e in world['service'].decisions(str(world['review'])) if e['name'] == 'r1.mp3']
    assert len(waiting) == 1 and waiting[0]['decision'].status == 'review'


def test_undo_skips_a_file_that_moved_since_and_restores_the_rest(world):
    batch = save(world, FIVE)
    changed = world['dest'] / 'Artist One' / 'Album One' / 'First Song.mp3'
    with open(changed, 'ab') as handle:
        handle.write(b'changed after the save')
    result = world['service'].undo_review(batch)
    assert result == {'moved_back': 2, 'failed': 1}
    assert changed.is_file(), 'the changed file is left alone where it is'
    assert (world['review'] / 'r2.mp3').is_file() and (world['review'] / 'r3.mp3').is_file()
    assert not (world['review'] / 'r1.mp3').exists()


def test_undo_twice_moves_nothing_the_second_time(world):
    batch = save(world, FIVE)
    assert world['service'].undo_review(batch) == {'moved_back': 3, 'failed': 0}
    assert world['service'].undo_review(batch) == {'moved_back': 0, 'failed': 0}
    assert sorted(p.name for p in world['review'].iterdir()) == sorted(NAMES)


def test_undo_reverses_every_batch_of_a_split_quick_fix(world):
    first = save(world, FIVE[:2])
    second = save(world, FIVE[2:3] + [('r4.mp3', 'Fourth Song', 'Artist Three', '')])
    assert first != second
    assert world['service'].undo_review(first)['moved_back'] == 2
    assert world['service'].undo_review(second)['moved_back'] == 2
    assert sorted(p.name for p in world['review'].iterdir()) == sorted(NAMES)


def test_undo_of_a_tagged_save_still_returns_the_file_to_review_under_its_name(tmp_path):
    world = build_world(tmp_path, tagger=write_tags)
    batch = save(world, FIVE[:1])
    assert world['service'].undo_review(batch) == {'moved_back': 1, 'failed': 0}
    back = world['review'] / 'r1.mp3'
    assert back.is_file() and back.stat().st_size > 0


def test_unknown_batch_is_404(world):
    with pytest.raises(KeyError):
        world['service'].undo_review('no-such-batch')
    server = SimpleNamespace(organizer=world['service'])
    status, body = organize_api.post(server, '/api/organize/review/undo', {'batch_id': 'no-such-batch'})
    assert status == 404 and body['code'] == 'review_batch_unknown'


def test_the_undo_route_answers_200_with_the_result(world):
    batch = save(world, FIVE[:1])
    server = SimpleNamespace(organizer=world['service'])
    status, body = organize_api.post(server, '/api/organize/review/undo', {'batch_id': batch})
    assert status == 200 and body == {'moved_back': 1, 'failed': 0}
