"""An uncertain edition is never a confirmed cover; a confirmed cover is never written to a file unless its rights allow it.

* ONE release the approved recordings agree on -> confirmed, and (as always) the cover of a verified release goes into the
  person's own organized copy.
* SEVERAL editions of one release group -> the album is known, the edition is not: the group's cover is a SUGGESTION, labelled
  edition-unknown, displayed, never embedded; accepting it is the person's choice and keeps the Cover Art Archive attribution.
* Editions in different groups (a studio album and a live album of the same title) -> no cover at all.
* Rights and identity are separate: display and embed are asked separately and a restricted image says so.
Synthetic services: no network.
"""
import pytest

from meloshelf.application.album_art import AlbumArtService
from meloshelf.application.album_covers import AlbumCoverService
from meloshelf.domain.artwork_rights import CONFIRMED, MISSING, RESTRICTED, SUGGESTED, Rights, rights_for, usage_state
from meloshelf.domain.models import Track
from meloshelf.infrastructure.artwork import ArtworkCache
from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.match_store import MatchStore
from meloshelf.infrastructure.repository import LibraryRepository

R1 = '11111111-1111-4111-8111-111111111111'
R2 = '22222222-2222-4222-8222-222222222222'
R3 = '33333333-3333-4333-8333-333333333333'
G1 = '99999999-0000-4000-8000-000000000001'
G2 = '99999999-0000-4000-8000-000000000002'
JPEG = b'\xff\xd8\xff\xe0' + b'C' * 500


def rel(release_id, title, group, secondary=()):
    return {'id': release_id, 'title': title, 'date': '', 'country': '', 'primary_type': 'Album', 'group_id': group,
            'secondary_types': list(secondary)}


@pytest.fixture
def env(tmp_path):
    db = Database(tmp_path / 'lib.sqlite3')
    db.initialize()
    requests = []

    def fetch(url):
        requests.append(url)
        return ('image', 'image/jpeg', JPEG)

    cache = ArtworkCache(db, tmp_path / 'art', fetch=fetch)
    covers = AlbumCoverService(db, cache, tmp_path / 'covers')
    store = MatchStore(db)
    art = AlbumArtService(store, covers, cache, tmp_path / 'organize-covers')
    return {'db': db, 'covers': covers, 'art': art, 'requests': requests, 'tmp': tmp_path}


def approve(db, path, album, details, recording='rec-1', artist='Nirvana'):
    LibraryRepository(db).save_many([Track(path, 1, '.mp3', 1, 'T', artist, album, '', 'tagged')])
    MatchStore(db).put_result(path, 1, 1, 'matched', {'candidates': [{'recording_id': recording, 'title': 'T', 'release_details': details}]},
                              recording_status='AUTO_APPROVED')


class Wanted:
    """The two fields of an organize decision that the cover lookup reads."""

    def __init__(self, album, artist='Nirvana'):
        self.album, self.artist = album, artist


def decision(album, artist='Nirvana'):
    return Wanted(album, artist)


# ── identity ─────────────────────────────────────────────────────────────────

def test_one_agreed_release_is_a_confirmed_cover_written_to_the_copy_only_when_the_person_allows_it(env):
    approve(env['db'], '/1.mp3', 'Nevermind', [rel(R1, 'Nevermind', G1)])
    found = env['art'].lookup('Nevermind', 'Nirvana', ())
    assert found['state'] == 'confirmed' and found['embeddable'] is False and found['source'] == 'coverartarchive'
    assert env['art'].cover_for(decision('Nevermind'), {'paths': []}) == ''
    env['art'].store.set_setting('embed_covers', True)
    assert env['art'].lookup('Nevermind', 'Nirvana', ())['embeddable'] is True
    assert env['art'].cover_for(decision('Nevermind'), {'paths': []}) != ''


def test_several_editions_of_one_group_give_a_suggestion_that_is_shown_but_not_embedded(env):
    both = [rel(R1, 'Nevermind', G1), rel(R2, 'Nevermind', G1)]
    approve(env['db'], '/1.mp3', 'Nevermind', both)
    found = env['art'].lookup('Nevermind', 'Nirvana', ())
    assert found['state'] == 'plausible' and found['embeddable'] is False
    assert found['edition'] == 'unknown' and found['group_id'] == G1 and found['data'] == JPEG
    assert env['art'].cover_for(decision('Nevermind'), {'paths': []}) == ''


def test_the_description_of_an_uncertain_edition_says_so(env):
    approve(env['db'], '/1.mp3', 'Nevermind', [rel(R1, 'Nevermind', G1), rel(R2, 'Nevermind', G1)])
    info = env['art'].describe('Nevermind', 'Nirvana')
    assert info['state'] == 'plausible' and info['edition'] == 'unknown' and info['embeddable'] is False
    assert info['rights']['embed'] is False and info['usage']['embed'] == RESTRICTED and info['usage']['display'] == SUGGESTED


def test_a_studio_and_a_live_album_with_one_title_get_no_cover(env):
    mixed = [rel(R1, 'Unplugged', G1), rel(R3, 'Unplugged', G2, secondary=['Live'])]
    approve(env['db'], '/1.mp3', 'Unplugged', mixed)
    found = env['art'].lookup('Unplugged', 'Nirvana', ())
    assert found['state'] == 'missing' and 'data' not in found
    assert env['requests'] == []


def test_accepting_the_edition_unknown_suggestion_is_the_persons_choice_with_the_source_kept(env):
    approve(env['db'], '/1.mp3', 'Nevermind', [rel(R1, 'Nevermind', G1), rel(R2, 'Nevermind', G1)])
    assert env['art'].accept('Nevermind', 'Nirvana') is True
    found = env['art'].lookup('Nevermind', 'Nirvana', ())
    assert found['state'] == 'confirmed' and found['data'] == JPEG
    standing = env['covers'].decisions()[-1]
    assert standing['action'] == 'set' and standing['note'].startswith('accepted suggestion')


def test_a_person_who_cleared_the_cover_keeps_no_cover(env):
    approve(env['db'], '/1.mp3', 'Nevermind', [rel(R1, 'Nevermind', G1)])
    env['covers'].clear_manual('Nevermind', 'Nirvana')
    assert env['art'].lookup('Nevermind', 'Nirvana', ())['state'] == 'missing'


def test_the_cover_of_a_verified_release_is_requested_once(env):
    approve(env['db'], '/1.mp3', 'Nevermind', [rel(R1, 'Nevermind', G1)])
    for _ in range(3):
        env['art'].lookup('Nevermind', 'Nirvana', ())
    assert len(env['requests']) == 1


# ── rights are separate from identity ────────────────────────────────────────

def test_rights_by_provider():
    assert rights_for('coverartarchive', origin='release').embed is False
    assert rights_for('coverartarchive', origin='release', embed_covers=True).embed is True
    assert rights_for('coverartarchive', origin='group') == Rights(True, False, rights_for('coverartarchive', origin='group').basis)
    for provider in ('fanart.tv', 'theaudiodb', 'wikimedia'):
        r = rights_for(provider)
        assert r.display is True and r.embed is False and r.basis
    assert rights_for('user').embed is True
    assert rights_for('somewhere-else').display is False


def test_accepting_a_provider_image_does_not_grant_embedding():
    assert rights_for('fanart.tv', accepted=True).embed is False
    assert 'does not grant' in rights_for('fanart.tv', accepted=True).basis


def test_the_embedding_decision_that_rests_on_convention_is_the_persons_switch_and_off_by_default(env):
    approve(env['db'], '/1.mp3', 'Nevermind', [rel(R1, 'Nevermind', G1)])
    assert env['art'].describe('Nevermind', 'Nirvana')['rights']['embed'] is False
    assert env['art'].describe('Nevermind', 'Nirvana')['usage']['embed'] == RESTRICTED
    env['art'].store.set_setting('embed_covers', True)
    assert env['art'].describe('Nevermind', 'Nirvana')['usage'] == {'display': CONFIRMED, 'embed': CONFIRMED}
    env['art'].store.set_setting('embed_covers', False)                      # reversible for future operations
    assert env['art'].cover_for(decision('Nevermind'), {'paths': []}) == ''


@pytest.mark.parametrize('identity,right,purpose,expected', [
    ('confirmed', Rights(True, True, ''), 'display', CONFIRMED),
    ('confirmed', Rights(True, False, ''), 'embed', RESTRICTED),
    ('confirmed', Rights(True, False, ''), 'display', CONFIRMED),
    ('suggested', Rights(True, True, ''), 'display', SUGGESTED),
    ('plausible', Rights(True, True, ''), 'embed', SUGGESTED),
    ('suggested', Rights(True, False, ''), 'embed', RESTRICTED),
    ('missing', Rights(True, True, ''), 'display', MISSING),
    ('confirmed', Rights(False, False, ''), 'display', RESTRICTED),
])
def test_usage_states_combine_identity_and_rights(identity, right, purpose, expected):
    assert usage_state(identity, right, purpose) == expected
