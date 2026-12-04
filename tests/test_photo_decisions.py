"""A person's decisions about artist photographs are authoritative.

Two different things can be rejected and they are kept apart:
* an IDENTITY ("this credit is not that MusicBrainz artist"): the artist ID is then not verified, so no photograph is
  fetched for it. This is recorded in the artist link decisions and was ignored by the photograph service.
* an IMAGE ("not this photograph"): the exact image (by where it came from and by its bytes) is never applied again, for
  this artist only; other images of the artist stay eligible. An append-only log with an explicit reconsider.
Fixtures are fakes; nothing contacts a service.
"""
import hashlib

import pytest

from meloshelf.application.artist_photos import ArtistPhotoService, PhotoError
from meloshelf.domain.artist_identity import ArtistCandidate, decide_link
from meloshelf.domain.models import Track
from meloshelf.infrastructure.artist_identity_store import ArtistLinks
from meloshelf.infrastructure.artist_suggestions import SuggestionDecisions
from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.repository import LibraryRepository

JPEG = b'\xff\xd8\xff\xe0' + b'J' * 600
JPEG2 = b'\xff\xd8\xff\xe0' + b'K' * 700
MB = 'cc2c9c3c-b7bc-4b8b-84d8-4fbd8779e493'
MB2 = '0383dadf-2a4e-4d10-a46a-e9e041da8eb3'


class Wiki:
    def __init__(self, data=JPEG, file='Adele_2016.jpg', has_photo=True):
        self.data, self.file, self.has_photo = data, file, has_photo
        self.find_calls, self.download_calls = [], []

    def find(self, mb_id):
        self.find_calls.append(mb_id)
        if not self.has_photo:
            return {'status': 'none', 'reason': 'no image'}
        return {'status': 'found', 'file': self.file, 'license': 'CC BY-SA 4.0', 'author': 'A. Photographer',
                'source_url': 'https://commons.wikimedia.org/wiki/File:' + self.file, 'thumb_url': 'https://upload.wikimedia.org/' + self.file}

    def download(self, url):
        self.download_calls.append(url)
        return 'image/jpeg', self.data


class Extra:
    def __init__(self, url='https://assets.fanart.tv/fanart/a.jpg', data=JPEG2, name='fanart.tv'):
        self.url, self.data, self.name = url, data, name
        self.thumb_calls, self.download_calls = [], []

    def artist_thumb(self, mb_id):
        self.thumb_calls.append(mb_id)
        return {'provider': self.name, 'url': self.url, 'source_url': 'https://fanart.tv/artist/' + mb_id, 'license': 'fanart.tv community',
                'author': 'fanart.tv community', 'terms_url': '', 'embeddable': False}

    def download(self, url):
        self.download_calls.append(url)
        return 'image/jpeg', self.data


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / 'lib.sqlite3')
    database.initialize()
    LibraryRepository(database).save_many([Track('/a.mp3', 1, '.mp3', 1, 'T', 'Adele', 'A', '', 'tagged'),
                                           Track('/b.mp3', 1, '.mp3', 1, 'T', 'Adela', 'B', '', 'tagged')])
    links = ArtistLinks(database)
    links.record('Adele', decide_link('Adele', [ArtistCandidate(MB, 'Adele', 100)]), looked_up_at=1.0)
    links.record('Adela', decide_link('Adela', [ArtistCandidate(MB2, 'Adela', 100)]), looked_up_at=1.0)
    return database


def service(db, tmp_path, wiki, extras=None):
    return ArtistPhotoService(db, tmp_path / 'photos', wiki, extras=extras)


# ── identity rejection ────────────────────────────────────────────────────────

def test_a_rejected_identity_gets_no_photograph_and_no_request_is_made(db, tmp_path):
    SuggestionDecisions(db).decide('Adele', 'reject', mb_artist_id=MB, albums=['A'])
    wiki = Wiki()
    assert service(db, tmp_path, wiki).ensure(MB)['status'] == 'unverified'
    assert wiki.find_calls == []


def test_an_accept_followed_by_a_reject_is_not_verified(db, tmp_path):
    decisions = SuggestionDecisions(db)
    decisions.decide('Adele', 'accept', mb_artist_id=MB, albums=['A'])
    decisions.decide('Adele', 'reject', mb_artist_id=MB, albums=['A'])
    wiki = Wiki()
    assert service(db, tmp_path, wiki).ensure(MB)['status'] == 'unverified' and wiki.find_calls == []


def test_a_reject_of_one_artist_does_not_touch_an_artist_with_a_similar_name(db, tmp_path):
    SuggestionDecisions(db).decide('Adele', 'reject', mb_artist_id=MB, albums=['A'])
    wiki = Wiki()
    assert service(db, tmp_path, wiki).ensure(MB2)['status'] == 'available'
    assert wiki.find_calls == [MB2]


def test_undoing_the_identity_rejection_makes_the_artist_eligible_again(db, tmp_path):
    decisions = SuggestionDecisions(db)
    event = decisions.decide('Adele', 'reject', mb_artist_id=MB, albums=['A'])
    svc = service(db, tmp_path, Wiki())
    assert svc.ensure(MB)['status'] == 'unverified'
    decisions.undo(event)
    assert svc.ensure(MB)['status'] == 'available'


def test_a_photograph_already_stored_for_a_rejected_identity_is_not_served(db, tmp_path):
    svc = service(db, tmp_path, Wiki())
    assert svc.ensure(MB)['status'] == 'available' and svc.image(MB) is not None
    SuggestionDecisions(db).decide('Adele', 'reject', mb_artist_id=MB, albums=['A'])
    assert svc.image(MB) is None and svc.info(MB) is None and MB not in svc.summaries([MB])


def test_the_batch_never_asks_for_a_rejected_identity(db, tmp_path):
    from meloshelf.application.photo_batch import PhotoBatch
    from meloshelf.infrastructure.match_store import MatchStore
    SuggestionDecisions(db).decide('Adele', 'reject', mb_artist_id=MB, albums=['A'])
    svc = service(db, tmp_path, Wiki())
    batch = PhotoBatch(MatchStore(db), LibraryRepository(db), svc)
    assert batch.pending() == [MB2]


def test_photo_batch_does_not_start_second_identity_lookup_while_one_is_running(db, tmp_path):
    from meloshelf.application.photo_batch import PhotoBatch
    from meloshelf.infrastructure.match_store import MatchStore
    svc = service(db, tmp_path, Wiki())
    batch = PhotoBatch(MatchStore(db), LibraryRepository(db), svc,
                       identity_client=lambda: (_ for _ in ()).throw(AssertionError('duplicate identity lookup')),
                       identity_busy=lambda: True)
    assert batch.start()['started']
    assert batch.wait(5)
    assert batch.status()['state'] == 'done'


# ── image rejection ───────────────────────────────────────────────────────────

def test_a_rejected_image_is_not_applied_again_and_not_downloaded_again(db, tmp_path):
    wiki = Wiki()
    svc = service(db, tmp_path, wiki)
    svc.ensure(MB)
    event = svc.reject_image(MB, note='wrong person')
    assert svc.image(MB) is None and svc.info(MB) is None
    assert svc.ensure(MB)['status'] == 'rejected_image'
    assert len(wiki.download_calls) == 1 and event > 0


def test_the_rejection_survives_a_restart(db, tmp_path):
    wiki = Wiki()
    service(db, tmp_path, wiki).ensure(MB)
    service(db, tmp_path, wiki).reject_image(MB)
    again = Wiki()
    reopened = ArtistPhotoService(Database(db.path), tmp_path / 'photos', again)
    assert reopened.ensure(MB)['status'] == 'rejected_image' and reopened.image(MB) is None
    assert again.download_calls == []


def test_an_automatic_refresh_after_a_new_provider_does_not_reapply_the_rejected_image(db, tmp_path):
    wiki = Wiki()
    svc = service(db, tmp_path, wiki)
    svc.ensure(MB)
    svc.reject_image(MB)
    extra = Extra()
    svc2 = service(db, tmp_path, wiki, extras=[extra])
    result = svc2.ensure(MB)
    assert result['status'] == 'available' and result['provenance'] == 'fanart.tv'
    assert len(wiki.download_calls) == 1                                  # the rejected Commons file was not fetched again
    assert svc2.info(MB)['provenance'] == 'fanart.tv'


def test_a_rejected_image_of_an_extra_provider_is_skipped_by_its_address(db, tmp_path):
    wiki = Wiki(has_photo=False)
    first = Extra(url='https://assets.fanart.tv/fanart/a.jpg', data=JPEG2)
    svc = service(db, tmp_path, wiki, extras=[first])
    assert svc.ensure(MB)['provenance'] == 'fanart.tv'
    svc.reject_image(MB)
    again = Extra(url='https://assets.fanart.tv/fanart/a.jpg', data=JPEG2)               # the same picture, offered again
    second = Extra(url='https://www.theaudiodb.com/images/b.jpg', data=JPEG, name='theaudiodb')
    reopened = service(db, tmp_path, wiki, extras=[again, second])                       # a provider was added: the answer reopens
    assert reopened.ensure(MB)['provenance'] == 'theaudiodb'
    assert again.download_calls == [] and len(first.download_calls) == 1               # the rejected address is never fetched again
    assert reopened.image(MB)[1] == JPEG


def test_the_same_bytes_from_another_address_are_refused_after_one_download(db, tmp_path):
    wiki = Wiki(data=JPEG)
    svc = service(db, tmp_path, wiki)
    svc.ensure(MB)
    svc.reject_image(MB)
    twin = Extra(url='https://assets.fanart.tv/fanart/twin.jpg', data=JPEG)
    other = service(db, tmp_path, wiki, extras=[twin])
    assert other.ensure(MB)['status'] == 'rejected_image'
    assert len(twin.download_calls) == 1 and other.image(MB) is None


def test_a_rejection_belongs_to_one_artist(db, tmp_path):
    svc = service(db, tmp_path, Wiki())
    svc.ensure(MB)
    svc.ensure(MB2)
    svc.reject_image(MB)
    assert svc.image(MB2) is not None and svc.info(MB2)['provenance'] == 'wikimedia'


def test_reconsidering_makes_the_rejected_image_eligible_again(db, tmp_path):
    wiki = Wiki()
    svc = service(db, tmp_path, wiki)
    svc.ensure(MB)
    event = svc.reject_image(MB)
    assert svc.ensure(MB)['status'] == 'rejected_image'
    svc.reconsider_image(event)
    assert svc.ensure(MB)['status'] == 'available' and svc.image(MB)[1] == JPEG
    assert [d['action'] for d in svc.rejections(MB)] == ['reject', 'reconsider']      # history is kept, never edited


def test_reject_and_reconsider_refuse_nonsense(db, tmp_path):
    svc = service(db, tmp_path, Wiki())
    with pytest.raises(PhotoError):
        svc.reject_image(MB)                                              # nothing to reject yet
    svc.ensure(MB)
    event = svc.reject_image(MB)
    svc.reconsider_image(event)
    with pytest.raises(PhotoError):
        svc.reconsider_image(event)                                       # already reconsidered
    with pytest.raises(PhotoError):
        svc.reconsider_image(99999)


# ── manual choices ────────────────────────────────────────────────────────────

def test_an_automatic_refresh_never_overrides_a_manual_photograph(db, tmp_path):
    wiki = Wiki()
    svc = service(db, tmp_path, wiki)
    svc.set_manual(MB, 'image/jpeg', JPEG2, note='mine')
    assert svc.ensure(MB)['status'] == 'manual'
    assert wiki.find_calls == [] and svc.image(MB)[1] == JPEG2 and svc.info(MB)['provenance'] == 'user'


def test_a_cleared_photograph_is_not_fetched_until_the_choice_is_undone(db, tmp_path):
    wiki = Wiki()
    svc = service(db, tmp_path, wiki)
    event = svc.clear_manual(MB)
    assert svc.ensure(MB)['status'] == 'cleared' and wiki.find_calls == []
    svc.undo(event)
    assert svc.ensure(MB)['status'] == 'available'


def test_a_manual_photograph_keeps_winning_after_a_rejection_of_the_provider_image(db, tmp_path):
    svc = service(db, tmp_path, Wiki())
    svc.ensure(MB)
    svc.set_manual(MB, 'image/jpeg', JPEG2)
    svc.reject_image(MB)
    assert svc.image(MB)[1] == JPEG2


def test_the_rejection_log_hashes_the_exact_image(db, tmp_path):
    svc = service(db, tmp_path, Wiki())
    svc.ensure(MB)
    svc.reject_image(MB)
    entry = svc.rejections(MB)[0]
    assert entry['image_sha256'] == hashlib.sha256(JPEG).hexdigest() and entry['provider'] == 'wikimedia'
    assert entry['locator'] == 'wikimedia:Adele_2016.jpg'


# ── what the artist page may offer ────────────────────────────────────────────

def test_controls_describe_the_photograph_state_for_the_page(db, tmp_path):
    svc = service(db, tmp_path, Wiki())
    assert svc.controls(MB) == {'provider_image': False, 'own': None, 'rejection': None}
    svc.ensure(MB)
    assert svc.controls(MB)['provider_image'] is True
    event = svc.reject_image(MB)
    assert svc.controls(MB) == {'provider_image': False, 'own': None, 'rejection': {'event_id': event, 'provider': 'wikimedia'}}
    svc.reconsider_image(event)
    assert svc.controls(MB)['rejection'] is None
    mine = svc.set_manual(MB, 'image/jpeg', JPEG2)
    assert svc.controls(MB) == {'provider_image': False, 'own': {'event_id': mine, 'cleared': False}, 'rejection': None}
    svc.undo(mine)
    assert svc.controls(MB)['own'] is None


def test_rejecting_a_photograph_never_changes_the_identity(db, tmp_path):
    svc = service(db, tmp_path, Wiki())
    svc.ensure(MB)
    svc.reject_image(MB)
    assert svc.verified(MB) and MB in svc.verified_ids()
