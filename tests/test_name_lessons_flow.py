"""Fixes saved in Needs Review teach MeloShelf about the other waiting songs; undoing the fixes forgets the lessons.

Real temporary audio files, an isolated database and the same routes the page uses.
"""
from types import SimpleNamespace

import pytest

from audio_fixtures import write_mp3
from meloshelf.application import organize_api
from meloshelf.application.jobs import JobService
from meloshelf.application.organize_service import OrganizeService
from meloshelf.domain.organize import REVIEW_FOLDER
from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.match_store import MatchStore
from test_organize_service import ScriptedRecognition

NAMES = ['Last Last - Burna Boy [MP3Juice].mp3', 'Essence - Wizkid [MP3Juice].mp3',
         'Calm Down - Rema.mp3', 'Peru - Fireboy [MP3Juice].mp3', 'Rock/Stone Song - Band.mp3']


@pytest.fixture
def world(tmp_path):
    source, dest = tmp_path / 'Music', tmp_path / 'Organized'
    for i, name in enumerate(NAMES):
        write_mp3(source / name, seed=70 + i)                     # untagged and unidentifiable: all wait in review
    db = Database(tmp_path / 'lib.sqlite3')
    db.initialize()
    recognition = ScriptedRecognition(MatchStore(db), {})
    jobs = JobService(db, recognition_factory=lambda offline, should_cancel: recognition)
    service = OrganizeService(db, jobs, tagger=None, free_space=lambda path: 10**12)
    assert service.run(str(source), str(dest))['review'] == len(NAMES)
    return {'service': service, 'db': db, 'review': dest / REVIEW_FOLDER,
            'server': SimpleNamespace(organizer=service, database=db, store=MatchStore(db))}


def review(world) -> dict:
    status, body = organize_api.get(world['server'], '/api/organize/review', {})
    assert status == 200
    return {item['name']: item for item in body['items']}


def save(world, rows) -> str:
    service = world['service']
    started = service.start_review([{'path': str(world['review'] / name), 'title': title, 'artist': artist, 'album': ''}
                                    for name, title, artist in rows])
    service._thread.join(60)
    return started['batch_id']


def first_reading(item) -> dict:
    return next(c for c in item['candidates'] if c['source'] == 'filename')


def test_fixes_teach_the_order_and_the_noise_then_undo_forgets_them(world):
    before = review(world)
    assert first_reading(before['Calm Down - Rema.mp3'])['ambiguous'] is True

    batch = save(world, [('Last Last - Burna Boy [MP3Juice].mp3', 'Last Last', 'Burna Boy'),
                         ('Essence - Wizkid [MP3Juice].mp3', 'Essence', 'Wizkid')])

    after = review(world)
    calm = first_reading(after['Calm Down - Rema.mp3'])
    assert (calm['title'], calm['artist'], calm['evidence']) == ('Calm Down', 'Rema', 'learned')
    peru = first_reading(after['Peru - Fireboy [MP3Juice].mp3'])
    assert (peru['title'], peru['artist']) == ('Peru', 'Fireboy')

    status, body = organize_api.get(world['server'], '/api/organize/lessons', {})
    kinds = {(l['kind'], l['value']) for l in body['lessons']}
    assert ('order', 'title_artist') in kinds and ('noise', 'MP3Juice') in kinds
    order = next(l for l in body['lessons'] if l['kind'] == 'order')
    assert order['folder'] == 'Music' and order['files'] == 2      # the folder the songs came from, not the review folder

    world['service'].undo_review(batch)
    status, body = organize_api.get(world['server'], '/api/organize/lessons', {})
    assert body['lessons'] == []
    assert first_reading(review(world)['Calm Down - Rema.mp3'])['ambiguous'] is True


def test_a_lesson_forgotten_from_settings_is_no_longer_used(world):
    save(world, [('Last Last - Burna Boy [MP3Juice].mp3', 'Last Last', 'Burna Boy'),
                 ('Essence - Wizkid [MP3Juice].mp3', 'Essence', 'Wizkid')])
    status, body = organize_api.get(world['server'], '/api/organize/lessons', {})
    noise = next(l for l in body['lessons'] if l['kind'] == 'noise')
    status, done = organize_api.post(world['server'], '/api/organize/lessons/forget', {'kind': 'noise', 'key': noise['key']})
    assert status == 200 and done['forgotten'] == 2
    assert first_reading(review(world)['Peru - Fireboy [MP3Juice].mp3'])['artist'] == 'Fireboy [MP3Juice]'


def test_an_order_learned_in_one_source_folder_does_not_apply_to_another(world):
    save(world, [('Last Last - Burna Boy [MP3Juice].mp3', 'Last Last', 'Burna Boy'),
                 ('Essence - Wizkid [MP3Juice].mp3', 'Essence', 'Wizkid')])
    after = review(world)
    assert first_reading(after['Calm Down - Rema.mp3'])['evidence'] == 'learned'
    assert first_reading(after['Stone Song - Band.mp3'])['ambiguous'] is True


def test_a_fix_saved_again_after_an_undo_still_learns_the_folder_the_songs_came_from(world):
    rows = [('Last Last - Burna Boy [MP3Juice].mp3', 'Last Last', 'Burna Boy'),
            ('Essence - Wizkid [MP3Juice].mp3', 'Essence', 'Wizkid')]
    world['service'].undo_review(save(world, rows))
    save(world, rows)
    status, body = organize_api.get(world['server'], '/api/organize/lessons', {})
    orders = [l for l in body['lessons'] if l['kind'] == 'order']
    assert [(l['folder'], l['files']) for l in orders] == [('Music', 2)]
    groups = {item['name']: item['origin_folder'] for item in review(world).values()}
    assert groups['Calm Down - Rema.mp3'] == ''                    # still known as a song from the top of Music


def test_one_fix_alone_does_not_teach_noise(world):
    save(world, [('Last Last - Burna Boy [MP3Juice].mp3', 'Last Last', 'Burna Boy')])
    reading = first_reading(review(world)['Peru - Fireboy [MP3Juice].mp3'])
    assert (reading['title'], reading['artist']) == ('Peru', 'Fireboy [MP3Juice]')    # the order is learned, the noise is not
