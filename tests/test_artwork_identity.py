"""The photograph pass works from the verified MusicBrainz identities of approved recordings.

* An artist ID credited on approved recordings is looked up once, however many recordings carry it, with no name search.
* Primary and featured artists are separate identities with their own photographs; a collaborator's photograph never becomes the
  primary artist's.
* Two artists with similar names and different IDs keep separate photographs; one name with two IDs gets none until a person chooses.
* A suggested or unlinked identity gets nothing; a known identity is not asked about again.
Synthetic library and fake provider: no network.
"""
import hashlib

import pytest

from meloshelf.application.artist_photos import ArtistPhotoService
from meloshelf.application.photo_batch import PhotoBatch
from meloshelf.domain.models import Track
from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.match_store import MatchStore
from meloshelf.infrastructure.repository import LibraryRepository

KYGO = 'ba0e7638-0cd6-4ff4-8987-c3e224d22c23'
SELENA = 'e4bc69e2-a064-4f93-ada1-f7f209cc1cc3'
KYGA = '12345678-0000-4000-8000-000000000001'
JOHN1 = '12345678-0000-4000-8000-000000000011'
JOHN2 = '12345678-0000-4000-8000-000000000012'


def jpeg_for(mb_id):
    return b'\xff\xd8\xff\xe0' + hashlib.sha256(mb_id.encode()).digest() * 20


class Provider:
    def __init__(self):
        self.find_calls, self.last = [], None

    def find(self, mb_id):
        self.find_calls.append(mb_id)
        self.last = mb_id
        return {'status': 'found', 'file': mb_id + '.jpg', 'license': 'CC BY 4.0', 'author': 'Someone',
                'source_url': 'https://commons.wikimedia.org/wiki/File:' + mb_id + '.jpg', 'thumb_url': 'https://upload.wikimedia.org/' + mb_id}

    def download(self, url):
        return 'image/jpeg', jpeg_for(url.rsplit('/', 1)[1])


@pytest.fixture
def lib(tmp_path):
    database = Database(tmp_path / 'lib.sqlite3')
    database.initialize()
    return {'db': database, 'tmp': tmp_path, 'n': 0}


def approve(lib, credit_text, credits, *, album='Album'):
    """One approved recording: the file's artist tag and the credited artists with their MusicBrainz IDs."""
    lib['n'] += 1
    path = f"C:/m/{lib['n']}.mp3"
    LibraryRepository(lib['db']).save_many([Track(path, 1, '.mp3', 1, f"Song {lib['n']}", credit_text, album, '', 'tagged')])
    candidate = {'recording_id': f"11111111-0000-4000-8000-{lib['n']:012d}", 'title': 'Song', 'artist': credit_text,
                 'artist_credits': [{'name': n, 'artist_name': n, 'mb_artist_id': i, 'joinphrase': j} for n, i, j in credits]}
    MatchStore(lib['db']).put_result(path, 1, 1, 'review', {'candidates': [candidate]}, recording_status='AUTO_APPROVED')


def run_pass(lib):
    provider = Provider()
    photos = ArtistPhotoService(lib['db'], lib['tmp'] / 'photos', provider)
    batch = PhotoBatch(MatchStore(lib['db']), LibraryRepository(lib['db']), photos)
    assert batch.start()['started']
    batch.wait(30)
    return provider, photos, batch


def identities(lib):
    return {r['name']: r for r in LibraryRepository(lib['db']).identity_records()}


def test_a_credited_id_is_asked_once_however_many_recordings_carry_it_and_no_name_is_searched(lib):
    for _ in range(4):
        approve(lib, 'Kygo', [('Kygo', KYGO, '')])
    provider, photos, batch = run_pass(lib)
    assert provider.find_calls == [KYGO] and batch.status()['counts'] == {'available': 1}
    assert photos.image(KYGO)[1] == jpeg_for(KYGO)


def test_a_second_pass_asks_about_nobody_again(lib):
    approve(lib, 'Kygo', [('Kygo', KYGO, '')])
    provider, photos, batch = run_pass(lib)
    assert batch.start()['total'] == 0 and provider.find_calls == [KYGO]


def test_primary_and_featured_artists_have_their_own_photographs(lib):
    approve(lib, 'Kygo feat. Selena Gomez', [('Kygo', KYGO, ' feat. '), ('Selena Gomez', SELENA, '')])
    provider, photos, _ = run_pass(lib)
    found = identities(lib)
    assert found['Kygo']['mb_artist_id'] == KYGO and found['Selena Gomez']['mb_artist_id'] == SELENA
    assert photos.image(found['Kygo']['mb_artist_id'])[1] == jpeg_for(KYGO)
    assert photos.image(found['Selena Gomez']['mb_artist_id'])[1] == jpeg_for(SELENA)
    assert photos.image(KYGO)[1] != photos.image(SELENA)[1]
    assert sorted(provider.find_calls) == sorted([KYGO, SELENA])


def test_a_collaborators_photograph_is_not_shown_for_the_primary_artist_card(lib):
    approve(lib, 'Selena Gomez feat. Kygo', [('Selena Gomez', SELENA, ' feat. '), ('Kygo', KYGO, '')])
    _, photos, _ = run_pass(lib)
    cards = identities(lib)
    summaries = photos.summaries([r['mb_artist_id'] for r in cards.values()])
    assert summaries[cards['Selena Gomez']['mb_artist_id']]['provider_entity']['artist'] == SELENA
    assert summaries[cards['Kygo']['mb_artist_id']]['provider_entity']['artist'] == KYGO


def test_similar_names_with_different_ids_keep_separate_photographs(lib):
    approve(lib, 'Kygo', [('Kygo', KYGO, '')])
    approve(lib, 'Kyga', [('Kyga', KYGA, '')], album='Other')
    _, photos, _ = run_pass(lib)
    assert photos.image(KYGO)[1] == jpeg_for(KYGO) and photos.image(KYGA)[1] == jpeg_for(KYGA)


def test_one_name_with_two_ids_gets_no_photograph_until_a_person_chooses(lib):
    approve(lib, 'John Smith', [('John Smith', JOHN1, '')], album='One')
    approve(lib, 'John Smith', [('John Smith', JOHN2, '')], album='Two')
    provider, _, batch = run_pass(lib)
    assert provider.find_calls == [] and batch.status()['total'] == 0


def test_a_text_suggestion_gets_no_photograph(lib):
    LibraryRepository(lib['db']).save_many([Track('C:/m/x.mp3', 1, '.mp3', 1, 'T', 'Kygo', 'A', '', 'tagged')])
    from meloshelf.domain.artist_identity import ArtistCandidate, decide_link
    from meloshelf.infrastructure.artist_identity_store import ArtistLinks
    ArtistLinks(lib['db']).record('Kygo', decide_link('Kygo', [ArtistCandidate(KYGO, 'Kygo', 85)]), looked_up_at=1.0)   # suggested
    provider, _, batch = run_pass(lib)
    assert provider.find_calls == [] and batch.status()['total'] == 0
