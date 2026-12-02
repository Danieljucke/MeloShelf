"""Artist identities taken from acoustically approved recordings.

The AcoustID answer itself carries no verified artist ID that MeloShelf uses: the IDs come from the MusicBrainz recording
lookup (``artist-credit[].artist.id``) that enriches each candidate. Those IDs are kept with the candidate and, for
approved recordings only, become artist links with provenance ``musicbrainz-recording``. A name search never replaces
them, two different IDs for one name stay unresolved, and a person's decisions keep the last word.
Fixtures are synthetic: no service is contacted.
"""
import pytest

from meloshelf.application.artist_lookup import ArtistLookup, link_recording_artists
from meloshelf.application.recognition import RecognitionService
from meloshelf.domain.models import Track
from meloshelf.infrastructure.artist_corrections import ArtistCorrections
from meloshelf.infrastructure.artist_identity_store import ArtistLinks
from meloshelf.infrastructure.artist_suggestions import SuggestionDecisions
from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.match_store import MatchStore
from meloshelf.infrastructure.music_api import RecordingCandidate, parse_artist_credits
from meloshelf.infrastructure.repository import LibraryRepository

A = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
B = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb'
C = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc'
REC1 = '11111111-0000-4000-8000-000000000001'
REC2 = '11111111-0000-4000-8000-000000000002'


def credit(name, mb_id, join='', canonical=None):
    return {'name': name, 'joinphrase': join, 'artist': {'id': mb_id, 'name': canonical or name}}


def payload(recording_id, credits, title='Song'):
    return {'id': recording_id, 'title': title, 'length': 200000, 'artist-credit': credits, 'releases': []}


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / 'lib.sqlite3')
    database.initialize()
    return database


def add(db, path, artist, recording_id, credits, status='AUTO_APPROVED', *, stored_credits=True):
    LibraryRepository(db).save_many([Track(path, 1, '.mp3', 1, 'Song', artist, 'Album', '', 'tagged')])
    candidate = {'recording_id': recording_id, 'title': 'Song', 'artist': artist}
    if stored_credits:
        candidate['artist_credits'] = list(parse_artist_credits(payload(recording_id, credits)))
    MatchStore(db).put_result(path, 1, 1, 'review', {'candidates': [candidate]}, recording_status=status)


class NoSearch:
    def search_artists(self, name, **kw):
        raise AssertionError(f'a name search was made for {name!r}')


# ── the recording lookup keeps the IDs ─────────────────────────────────────────

def test_parse_keeps_each_credited_artist_with_its_id_and_join_phrase():
    parsed = parse_artist_credits(payload(REC1, [credit('Kygo', A, ' feat. '), credit('Selena Gomez', B)]))
    assert parsed == ({'name': 'Kygo', 'artist_name': 'Kygo', 'mb_artist_id': A, 'joinphrase': ' feat. '},
                      {'name': 'Selena Gomez', 'artist_name': 'Selena Gomez', 'mb_artist_id': B, 'joinphrase': ''})


def test_an_invalid_or_missing_artist_id_is_kept_as_a_name_without_an_id():
    parsed = parse_artist_credits({'artist-credit': [{'name': 'X', 'artist': {'id': 'not-a-uuid'}}, 'garbage',
                                                     {'name': 'Y'}]})
    assert [(p['name'], p['mb_artist_id']) for p in parsed] == [('X', ''), ('Y', '')]


def test_acoustic_enrichment_stores_the_artist_ids_with_the_candidate(db):
    class FakeMB:
        def lookup_recording(self, recording_id):
            return payload(recording_id, [credit('Kygo', A, ' & '), credit('Selena Gomez', B)])
    service = RecognitionService(None, None, FakeMB(), MatchStore(db))
    enriched = service._enrich(RecordingCandidate(REC1, 'Song', 'Kygo', 0.98), [])
    assert enriched.artist == 'Kygo & Selena Gomez'
    assert [(c['name'], c['mb_artist_id']) for c in enriched.artist_credits] == [('Kygo', A), ('Selena Gomez', B)]


# ── approved recordings link their artists ─────────────────────────────────────

def test_primary_and_featured_artists_are_linked_to_their_own_ids(db):
    add(db, 'C:/m/1.mp3', 'Kygo feat. Selena Gomez', REC1, [credit('Kygo', A, ' feat. '), credit('Selena Gomez', B)])
    summary = link_recording_artists(db, clock=lambda: 5.0)
    links = ArtistLinks(db)
    assert (links.get('Kygo')['mb_artist_id'], links.get('Kygo')['status']) == (A, 'linked')
    assert (links.get('Selena Gomez')['mb_artist_id'], links.get('Selena Gomez')['status']) == (B, 'linked')
    assert links.get('Kygo')['provenance'] == 'musicbrainz-recording'
    assert summary['linked'] == 2
    assert 'REC' not in links.get('Kygo')['reason'] and '1 approved recording' in links.get('Kygo')['reason']


def test_a_linked_identity_is_reused_and_no_name_search_is_made(db):
    add(db, 'C:/m/1.mp3', 'Kygo feat. Selena Gomez', REC1, [credit('Kygo', A, ' feat. '), credit('Selena Gomez', B)])
    summary = ArtistLookup(db, NoSearch()).run()
    assert summary['skipped'] == 2 and summary['looked_up'] == 0
    assert ArtistLinks(db).get('Selena Gomez')['mb_artist_id'] == B


def test_a_pending_or_rejected_recording_links_nothing(db):
    add(db, 'C:/m/1.mp3', 'Kygo', REC1, [credit('Kygo', A)], status='NEEDS_REVIEW')
    add(db, 'C:/m/2.mp3', 'Kygo', REC2, [credit('Kygo', A)], status='REJECTED')
    link_recording_artists(db)
    assert ArtistLinks(db).get('Kygo') is None


def test_a_recording_the_person_chose_counts_with_the_candidate_they_chose(db):
    LibraryRepository(db).save_many([Track('C:/m/1.mp3', 1, '.mp3', 1, 'Song', 'Kygo', 'Album', '', 'tagged')])
    first = {'recording_id': REC1, 'artist_credits': [{'name': 'Kygo', 'artist_name': 'Kygo', 'mb_artist_id': A, 'joinphrase': ''}]}
    second = {'recording_id': REC2, 'artist_credits': [{'name': 'Kygo', 'artist_name': 'Kygo', 'mb_artist_id': C, 'joinphrase': ''}]}
    MatchStore(db).put_result('C:/m/1.mp3', 1, 1, 'review', {'candidates': [first, second]}, recording_status='USER_APPROVED')
    with db.write() as connection:
        connection.execute("UPDATE match_results SET decision='accepted', selected_recording_id=?", (REC2,))
    link_recording_artists(db)
    assert ArtistLinks(db).get('Kygo')['mb_artist_id'] == C


def test_two_ids_for_one_name_stay_ambiguous_and_are_not_confirmed(db):
    add(db, 'C:/m/1.mp3', 'John Smith', REC1, [credit('John Smith', A)])
    add(db, 'C:/m/2.mp3', 'John Smith', REC2, [credit('John Smith', C)])
    link_recording_artists(db)
    row = ArtistLinks(db).get('John Smith')
    assert row['status'] == 'ambiguous' and row['mb_artist_id'] is None
    assert {c['mb_artist_id'] for c in row['candidates']} == {A, C}


def test_a_credit_without_an_id_is_never_linked_by_its_name(db):
    add(db, 'C:/m/1.mp3', 'Nameless', REC1, [{'name': 'Nameless'}])
    link_recording_artists(db)
    assert ArtistLinks(db).get('Nameless') is None


def test_older_results_without_stored_credits_use_the_cached_recording_lookup(db):
    add(db, 'C:/m/1.mp3', 'Kygo', REC1, [], stored_credits=False)
    MatchStore(db).put_cache('musicbrainz:v1:' + REC1, payload(REC1, [credit('Kygo', A)]))
    link_recording_artists(db)
    assert ArtistLinks(db).get('Kygo')['mb_artist_id'] == A


def test_unicode_names_link_and_match_their_accented_variants(db):
    add(db, 'C:/m/1.mp3', 'Beyoncé', REC1, [credit('Beyoncé', A)])
    link_recording_artists(db)
    assert ArtistLinks(db).get('Beyonce')['mb_artist_id'] == A
    assert ArtistLinks(db).get('Beyoncé')['credit'] == 'Beyoncé'


# ── a name search never weakens a recording link ───────────────────────────────

def test_a_later_name_search_does_not_replace_or_flag_a_recording_link(db):
    add(db, 'C:/m/1.mp3', 'Kygo', REC1, [credit('Kygo', A)])
    link_recording_artists(db)

    class OtherAnswer:
        def search_artists(self, name, **kw):
            return [{'mb_artist_id': C, 'name': 'Kygo', 'score': 100, 'aliases': [], 'disambiguation': ''}]
    ArtistLookup(db, OtherAnswer(), force=True).run()
    row = ArtistLinks(db).get('Kygo')
    assert (row['status'], row['mb_artist_id'], row['provenance']) == ('linked', A, 'musicbrainz-recording')


def test_a_recording_link_that_disagrees_with_an_earlier_name_link_becomes_a_conflict_for_a_person(db):
    class Answer:
        def search_artists(self, name, **kw):
            return [{'mb_artist_id': C, 'name': 'Kygo', 'score': 100, 'aliases': [], 'disambiguation': ''}]
    LibraryRepository(db).save_many([Track('C:/m/0.mp3', 1, '.mp3', 1, 'Song', 'Kygo', 'Album', '', 'tagged')])
    ArtistLookup(db, Answer()).run()
    add(db, 'C:/m/1.mp3', 'Kygo', REC1, [credit('Kygo', A)])
    link_recording_artists(db)
    row = ArtistLinks(db).get('Kygo')
    assert (row['status'], row['mb_artist_id']) == ('conflict', C)


def test_a_name_search_answer_is_upgraded_when_the_recording_agrees(db):
    class Answer:
        def search_artists(self, name, **kw):
            return [{'mb_artist_id': A, 'name': 'Kygo', 'score': 85, 'aliases': [], 'disambiguation': ''}]
    LibraryRepository(db).save_many([Track('C:/m/0.mp3', 1, '.mp3', 1, 'Song', 'Kygo', 'Album', '', 'tagged')])
    ArtistLookup(db, Answer()).run()
    assert ArtistLinks(db).get('Kygo')['status'] == 'suggested'
    add(db, 'C:/m/1.mp3', 'Kygo', REC1, [credit('Kygo', A)])
    link_recording_artists(db)
    assert ArtistLinks(db).get('Kygo')['status'] == 'linked'


# ── a person keeps the last word ──────────────────────────────────────────────

def test_a_rejected_id_is_never_linked_again_from_a_recording(db):
    add(db, 'C:/m/1.mp3', 'Kygo', REC1, [credit('Kygo', A)])
    link_recording_artists(db)
    SuggestionDecisions(db).decide('Kygo', 'reject', A, albums=['Album'])
    with db.write() as connection:
        connection.execute('DELETE FROM artist_links')
    link_recording_artists(db)
    assert ArtistLinks(db).get('Kygo') is None


def test_keep_separate_stops_two_names_with_one_id_from_being_grouped(db):
    add(db, 'C:/m/1.mp3', 'Ana', REC1, [credit('Ana', A)])
    add(db, 'C:/m/2.mp3', 'Anna', REC2, [credit('Anna', A)])
    ArtistCorrections(db).keep_separate('Ana', 'Anna')
    link_recording_artists(db)
    identities, total = LibraryRepository(db).artist_identities()
    assert total == 2


def test_linking_is_idempotent(db):
    add(db, 'C:/m/1.mp3', 'Kygo', REC1, [credit('Kygo', A)])
    link_recording_artists(db, clock=lambda: 1.0)
    first = ArtistLinks(db).all()
    summary = link_recording_artists(db, clock=lambda: 2.0)
    assert ArtistLinks(db).all() == first and summary['unchanged'] == 1


# ── the credited name stays the library's name for the artist ────────────────────

def test_a_credit_that_differs_from_the_artists_own_name_keeps_the_credited_name(db):
    """Seen live: songs credited "Social Club" belong to the artist MusicBrainz calls "Social Club Misfits". The card, the profile
    page and the organized folder use the name the tags carry, so the link must not rename the artist."""
    add(db, 'C:/m/1.mp3', 'Social Club', REC1, [{'name': 'Social Club', 'joinphrase': '', 'artist': {'id': A, 'name': 'Social Club Misfits'}}])
    link_recording_artists(db)
    row = ArtistLinks(db).get('Social Club')
    assert (row['status'], row['mb_artist_id'], row['mb_name']) == ('linked', A, 'Social Club')
    assert row['candidates'][0]['name'] == 'Social Club' and 'Social Club Misfits' in row['candidates'][0]['disambiguation']
    cards = {r['name']: r for r in LibraryRepository(db).identity_records()}
    assert list(cards) == ['Social Club'] and cards['Social Club']['mb_artist_id'] == A
    assert LibraryRepository(db).artist_profile('Social Club') is not None


def test_the_folder_name_of_such_an_artist_stays_the_credited_name(db):
    from meloshelf.application.organize_service import OrganizeService
    add(db, 'C:/m/1.mp3', 'Social Club', REC1, [{'name': 'Social Club', 'joinphrase': '', 'artist': {'id': A, 'name': 'Social Club Misfits'}}])
    link_recording_artists(db)
    service = OrganizeService(db, jobs=None)
    assert service._folder_names(['Social Club']) == {'Social Club': 'Social Club'}
