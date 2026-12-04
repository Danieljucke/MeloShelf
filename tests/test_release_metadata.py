"""Release and track metadata from verified MusicBrainz releases, kept as facts with field-level provenance.

A recording can sit on many releases, so a track or disc number is never read from the recording: it comes only from
the tracklist of the ONE release the approved recordings of an album agree on (domain.artwork.verified_release). Several
editions leave the edition uncertain and the positions missing. A value that disagrees with the file's tags, with a
person's input or with a higher-precedence fact is stored as a conflict, never applied. Nothing here writes a music file.
Fixtures are synthetic: no service is contacted.
"""
import hashlib
import json

import pytest

from meloshelf.application.release_metadata import ReleaseMetadata
from meloshelf.domain.models import Track
from meloshelf.domain.provider_facts import Fact, HUMAN, VERIFIED, settle
from meloshelf.domain.release_metadata import normalize_isrc, parse_release, positions_of, version_mismatch
from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.fact_store import FactStore
from meloshelf.infrastructure.match_store import MatchStore
from meloshelf.infrastructure.music_api import APIError, OperationCancelled
from meloshelf.infrastructure.repository import LibraryRepository

ART = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
GUEST = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb'
G1 = '99999999-0000-4000-8000-000000000001'
R1 = '22222222-0000-4000-8000-000000000001'
R2 = '22222222-0000-4000-8000-000000000002'
R3 = '22222222-0000-4000-8000-000000000003'


def rec(n):
    return f'11111111-0000-4000-8000-{n:012d}'


def credit(name, mb_id, join=''):
    return {'name': name, 'joinphrase': join, 'artist': {'id': mb_id, 'name': name}}


def release(rid, title, discs, *, group=G1, secondary=(), date='2001-05-14', status='Official', artist='The Band', artist_id=ART):
    """discs: [[(recording number, title, [isrcs]), ...], ...]"""
    media = []
    for d, tracks in enumerate(discs, start=1):
        media.append({'position': d, 'format': 'CD', 'track-count': len(tracks), 'tracks': [
            {'position': t, 'number': str(t), 'title': title_, 'length': 200000,
             'recording': {'id': rec(n), 'title': title_, 'length': 200000, 'isrcs': isrcs,
                           'artist-credit': [credit(artist, artist_id)]}}
            for t, (n, title_, isrcs) in enumerate(tracks, start=1)]})
    return {'id': rid, 'title': title, 'date': date, 'status': status, 'country': 'XW',
            'artist-credit': [credit(artist, artist_id)],
            'release-group': {'id': group, 'title': title, 'primary-type': 'Album', 'secondary-types': list(secondary),
                              'first-release-date': '1999-03-01'},
            'media': media}


def detail(rid, title, group=G1):
    return {'id': rid, 'title': title, 'date': '', 'country': '', 'primary_type': 'Album', 'group_id': group,
            'secondary_types': []}


class FakeMB:
    def __init__(self, releases, fail=None):
        self.releases = releases
        self.calls = []
        self.fail = fail or {}

    def lookup_release(self, release_id):
        self.calls.append(release_id)
        if release_id in self.fail:
            raise self.fail[release_id]
        if release_id not in self.releases:
            raise APIError('Provider answered HTTP 404', status=404, kind='http_rejected')
        return self.releases[release_id]


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / 'lib.sqlite3')
    database.initialize()
    return database


def add(db, path, n, *, album='Album One', artist='The Band', title=None, details=None, status='AUTO_APPROVED',
        track_no=None, disc_no=None, year=''):
    title = title or f'Song {n}'
    LibraryRepository(db).save_many([Track(path, 10, '.mp3', 1, title, artist, album, year, 'tagged',
                                           track_no=track_no, disc_no=disc_no, numbers_indexed=True)])
    candidate = {'recording_id': rec(n), 'title': title, 'artist': artist, 'duration': 200.0,
                 'release_details': details if details is not None else [detail(R1, album)],
                 'artist_credits': [{'name': artist, 'artist_name': artist, 'mb_artist_id': ART, 'joinphrase': ''}]}
    MatchStore(db).put_result(path, 10, 1, 'review', {'candidates': [candidate]}, recording_status=status)


def facts(db, path):
    return {f.field: f for f in FactStore(db).facts('track', path)}


# ── pure rules ────────────────────────────────────────────────────────────────

def test_isrc_is_normalised_and_invalid_codes_are_dropped():
    assert normalize_isrc('us-rc1-76-07839') == 'USRC17607839'
    assert normalize_isrc(' GBAYE0601498 ') == 'GBAYE0601498'
    assert normalize_isrc('12345') == '' and normalize_isrc(None) == '' and normalize_isrc('USRC1760783X') == ''


def test_parse_keeps_multi_disc_positions_and_drops_broken_tracks():
    payload = release(R1, 'Album One', [[(1, 'A', [])], [(2, 'B', ['USRC17607839']), (3, 'C', [])]])
    payload['media'][1]['tracks'].append({'position': 'x', 'recording': 'nonsense'})
    parsed = parse_release(payload)
    assert parsed['disc_total'] == 2
    assert positions_of(parsed, rec(2)) == [{'disc': 2, 'track': 1, 'track_total': 2, 'number': '1', 'title': 'B',
                                             'isrcs': ['USRC17607839'], 'length': 200.0, 'format': 'CD'}]
    assert positions_of(parsed, rec(42)) == []


def test_parse_refuses_a_payload_that_is_not_a_release():
    assert parse_release({'id': 'nope'}) is None and parse_release([]) is None


def test_a_recording_that_appears_twice_on_a_release_has_two_positions():
    parsed = parse_release(release(R1, 'Album One', [[(1, 'A', []), (1, 'A', [])]]))
    assert len(positions_of(parsed, rec(1))) == 2


def test_live_and_studio_descriptors_that_contradict_are_a_version_mismatch():
    studio = parse_release(release(R1, 'Album One', [[(1, 'Song 1', [])]]))
    assert 'live' in version_mismatch('Song 1 (Live)', 'Album One', studio, positions_of(studio, rec(1))[0])
    live = parse_release(release(R1, 'Album One', [[(1, 'Song 1 (Live)', [])]], secondary=('Live',)))
    assert 'live' in version_mismatch('Song 1', 'Album One', live, positions_of(live, rec(1))[0])
    typed_live = parse_release(release(R1, 'Album One', [[(1, 'Song 1', [])]], secondary=('Live',)))
    assert 'studio' in version_mismatch('Song 1 (Studio Version)', 'Album One', typed_live, positions_of(typed_live, rec(1))[0])


def test_a_release_typed_live_is_not_a_mismatch_by_itself():
    """Seen live: the MTV Unplugged release group is typed Live, and its songs' own titles do not say 'live'."""
    parsed = parse_release(release(R1, 'Album One', [[(1, 'Song 1', [])]], secondary=('Live',)))
    assert version_mismatch('Song 1', 'Album One', parsed, positions_of(parsed, rec(1))[0]) == ''
    assert version_mismatch('Song 1 (Live)', 'Album One', parsed, positions_of(parsed, rec(1))[0]) == ''


def test_remix_and_remaster_descriptors_must_agree():
    parsed = parse_release(release(R1, 'Album One', [[(1, 'Song 1 (Remix)', [])]]))
    assert 'remix' in version_mismatch('Song 1', 'Album One', parsed, positions_of(parsed, rec(1))[0])
    parsed = parse_release(release(R1, 'Album One (Remastered)', [[(1, 'Song 1', [])]]))
    assert 'remaster' in version_mismatch('Song 1', 'Album One', parsed, positions_of(parsed, rec(1))[0])


def test_settle_never_lets_a_lower_level_replace_a_higher_one():
    human = Fact('track', 'p', 'date', '1999', provider='human', level=HUMAN, status='current')
    new = Fact('track', 'p', 'date', '2001', provider='musicbrainz', level=VERIFIED)
    assert settle(new, [human]).status == 'conflict'
    assert settle(Fact('track', 'p', 'date', '1999', provider='musicbrainz', level=VERIFIED), [human]).status == 'current'


def test_settle_keeps_a_differing_tag_and_records_the_disagreement():
    new = Fact('track', 'p', 'tracknumber', '3', provider='musicbrainz', level=VERIFIED)
    settled = settle(new, [], tag_value='7')
    assert settled.status == 'conflict' and settled.evidence['tag_value'] == '7'
    assert settle(new, [], tag_value='03').status == 'current'
    assert settle(new, [], tag_value='').status == 'current'


# ── the service ───────────────────────────────────────────────────────────────

def test_a_verified_release_gives_confirmed_positions_dates_album_artist_and_isrc(db):
    add(db, 'C:/m/1.mp3', 1)
    add(db, 'C:/m/2.mp3', 2)
    mb = FakeMB({R1: release(R1, 'Album One', [[(1, 'Song 1', ['us-rc1-76-07839']), (2, 'Song 2', [])]])})
    summary = ReleaseMetadata(db, mb, clock=lambda: 100.0).run()
    assert mb.calls == [R1] and summary['requests'] == 1
    f = facts(db, 'C:/m/1.mp3')
    assert (f['tracknumber'].value, f['tracknumber'].status, f['tracknumber'].level) == ('1', 'current', VERIFIED)
    assert (f['tracktotal'].value, f['discnumber'].value) == ('2', '1')
    assert f['isrc'].value == 'USRC17607839'
    assert (f['date'].value, f['year'].value) == ('2001-05-14', '2001')
    assert f['albumartist'].value == 'The Band' and f['release_id'].value == R1
    assert f['recording_id'].value == rec(1) and json.loads(f['artist_ids'].value) == [ART]
    r = {x.field: x for x in FactStore(db).facts('release', R1)}           # stored once for the release, not per track
    assert (r['disctotal'].value, r['original_year'].value, r['release_group_id'].value) == ('1', '1999', G1)
    assert r['release_type'].value == 'Album' and r['release_status'].value == 'Official'
    assert json.loads(r['albumartist_ids'].value) == [ART] and r['title'].value == 'Album One'
    assert 'release_group_id' not in f and 'disctotal' not in f
    assert f['tracknumber'].provider == 'musicbrainz' and f['tracknumber'].provider_id == R1
    assert f['tracknumber'].retrieved_at == 100.0 and f['tracknumber'].source_url == 'https://musicbrainz.org/release/' + R1
    assert 'isrc' not in facts(db, 'C:/m/2.mp3')


def test_multi_disc_albums_keep_the_disc_of_each_track(db):
    add(db, 'C:/m/1.mp3', 1)
    add(db, 'C:/m/5.mp3', 5)
    mb = FakeMB({R1: release(R1, 'Album One', [[(1, 'Song 1', []), (2, 'x', [])], [(4, 'y', []), (5, 'Song 5', [])]])})
    ReleaseMetadata(db, mb).run()
    f = facts(db, 'C:/m/5.mp3')
    assert (f['discnumber'].value, f['tracknumber'].value, f['tracktotal'].value) == ('2', '2', '2')
    assert {x.field: x.value for x in FactStore(db).facts('release', R1)}['disctotal'] == '2'


def test_several_editions_leave_the_edition_uncertain_and_no_positions(db):
    both = [detail(R1, 'Album One'), detail(R2, 'Album One')]
    add(db, 'C:/m/1.mp3', 1, details=both)
    add(db, 'C:/m/2.mp3', 2, details=both)
    mb = FakeMB({})
    summary = ReleaseMetadata(db, mb).run()
    assert mb.calls == [] and summary['uncertain_albums'] == 1
    f = facts(db, 'C:/m/1.mp3')
    assert 'tracknumber' not in f and 'release_id' not in f
    assert f['edition'].value == 'uncertain' and f['edition'].status == 'suggested'
    assert set(f['edition'].evidence['release_ids']) == {R1, R2}
    assert f['release_group_id'].value == G1 and f['release_group_id'].status == 'current'


def test_editions_in_different_groups_give_no_group_either(db):
    both = [detail(R1, 'Album One', group=G1), detail(R3, 'Album One', group='99999999-0000-4000-8000-000000000002')]
    add(db, 'C:/m/1.mp3', 1, details=both)
    ReleaseMetadata(db, FakeMB({})).run()
    f = facts(db, 'C:/m/1.mp3')
    assert f['edition'].value == 'uncertain' and 'release_group_id' not in f


def test_a_live_track_for_a_studio_file_only_suggests(db):
    add(db, 'C:/m/1.mp3', 1)
    ReleaseMetadata(db, FakeMB({R1: release(R1, 'Album One', [[(1, 'Song 1 (Live)', [])]], secondary=('Live',))})).run()
    f = facts(db, 'C:/m/1.mp3')
    assert f['tracknumber'].status == 'suggested' and 'live' in f['tracknumber'].evidence['reason']


def test_a_song_from_a_live_album_whose_titles_agree_is_confirmed(db):
    add(db, 'C:/m/1.mp3', 1)
    ReleaseMetadata(db, FakeMB({R1: release(R1, 'Album One', [[(1, 'Song 1', [])]], secondary=('Live',))})).run()
    f = facts(db, 'C:/m/1.mp3')
    r = {x.field: x.value for x in FactStore(db).facts('release', R1)}
    assert f['tracknumber'].status == 'current' and json.loads(r['release_secondary_types']) == ['Live']


def test_a_repeated_run_over_an_unchanged_library_writes_nothing(db):
    add(db, 'C:/m/1.mp3', 1)
    mb = FakeMB({R1: release(R1, 'Album One', [[(1, 'Song 1', [])]])})
    assert ReleaseMetadata(db, mb, clock=lambda: 1.0).run()['facts_written'] > 0
    again = ReleaseMetadata(db, mb, clock=lambda: 2.0).run()
    assert again['facts_written'] == 0 and again['requests'] == 0


def test_facts_of_a_path_that_left_the_library_are_removed(db):
    add(db, 'C:/m/1.mp3', 1)
    ReleaseMetadata(db, FakeMB({R1: release(R1, 'Album One', [[(1, 'Song 1', [])]])})).run()
    with db.write() as connection:
        connection.execute("DELETE FROM tracks WHERE path='C:/m/1.mp3'")
    assert ReleaseMetadata(db, FakeMB({})).run()['facts_removed'] > 0 and facts(db, 'C:/m/1.mp3') == {}


def test_verified_facts_do_not_follow_different_audio_at_the_same_path(db):
    path = 'C:/m/1.mp3'
    add(db, path, 1)
    ReleaseMetadata(db, FakeMB({R1: release(R1, 'Album One', [[(1, 'Song 1', [])]])})).run()
    assert FactStore(db).fill_facts({path})[path]['tracknumber'] == '1'
    LibraryRepository(db).save_many([Track(path, 11, '.mp3', 2, 'Different song', 'The Band', 'Album One', '', 'tagged')])
    assert FactStore(db).fill_facts({path}) == {}


def test_replaced_file_cannot_rebuild_old_release_facts(db):
    path = 'C:/m/replaced.mp3'
    add(db, path, 1)
    original = FakeMB({R1: release(R1, 'Album One', [[(1, 'Song 1', [])]])})
    ReleaseMetadata(db, original).run()
    LibraryRepository(db).save_many([Track(path, 11, '.mp3', 2, 'Different song', 'The Band',
                                          'Album One', '', 'tagged')])
    provider = FakeMB({R1: release(R1, 'Album One', [[(1, 'Song 1', [])]])})
    result = ReleaseMetadata(db, provider).run()
    assert result['requests'] == 0
    assert FactStore(db).fill_facts({path}) == {}
    assert not any(f.status == 'current' and f.provider == 'musicbrainz'
                   for f in FactStore(db).facts('track', path))


def test_manual_identity_facts_do_not_follow_replaced_file(db):
    path = 'C:/m/manual.mp3'
    LibraryRepository(db).save_many([Track(path, 10, '.mp3', 1, '', '', '', '', 'review')])
    with db.write() as connection:
        connection.execute("""INSERT INTO manual_identities(path,size,mtime_ns,title,artist,album,created_at)
                              VALUES(?,?,?,?,?,?,?)""", (path, 10, 1, 'My song', 'My artist', 'My album', 1.0))
    ReleaseMetadata(db, FakeMB({})).run()
    assert FactStore(db).current('track', path)['artist'] == 'My artist'
    LibraryRepository(db).save_many([Track(path, 11, '.mp3', 2, 'Other', 'Other', '', '', 'tagged')])
    ReleaseMetadata(db, FakeMB({})).run()
    assert FactStore(db).current('track', path).get('artist') != 'My artist'
    assert FactStore(db).facts('track', path)  # retained for reconciliation/history


def test_a_recording_twice_on_the_release_only_suggests_a_position(db):
    add(db, 'C:/m/1.mp3', 1)
    ReleaseMetadata(db, FakeMB({R1: release(R1, 'Album One', [[(1, 'Song 1', []), (1, 'Song 1', [])]])})).run()
    assert facts(db, 'C:/m/1.mp3')['tracknumber'].status == 'suggested'


def test_a_release_that_does_not_list_the_recording_gives_no_positions(db):
    add(db, 'C:/m/1.mp3', 1)
    ReleaseMetadata(db, FakeMB({R1: release(R1, 'Album One', [[(7, 'Other', [])]])})).run()
    f = facts(db, 'C:/m/1.mp3')
    assert 'tracknumber' not in f and f['release_id'].status == 'suggested'


def test_a_differing_tag_is_kept_and_the_release_value_is_a_conflict(db):
    add(db, 'C:/m/1.mp3', 1, track_no=9, year='1990')
    ReleaseMetadata(db, FakeMB({R1: release(R1, 'Album One', [[(1, 'Song 1', [])]])})).run()
    f = facts(db, 'C:/m/1.mp3')
    assert f['tracknumber'].status == 'conflict' and f['tracknumber'].evidence['tag_value'] == '9'
    assert f['year'].status == 'conflict'


def test_a_persons_identity_wins_and_edition_values_become_suggestions(db):
    add(db, 'C:/m/1.mp3', 1)
    with db.write() as connection:
        connection.execute("INSERT INTO manual_identities(path,size,mtime_ns,title,artist,album,created_at) "
                           "VALUES('C:/m/1.mp3',10,1,'Song 1','The Band','My Own Album',5)")
    ReleaseMetadata(db, FakeMB({R1: release(R1, 'Album One', [[(1, 'Song 1', [])]])})).run()
    f = facts(db, 'C:/m/1.mp3')
    current = FactStore(db).current('track', 'C:/m/1.mp3')
    assert current['album'] == 'My Own Album'
    assert f['tracknumber'].status == 'suggested'
    assert [x.status for x in FactStore(db).facts('track', 'C:/m/1.mp3') if x.field == 'album' and x.provider == 'musicbrainz'] == ['conflict']


def test_a_human_fact_already_stored_is_never_replaced(db):
    add(db, 'C:/m/1.mp3', 1)
    FactStore(db).put_many([Fact('track', 'C:/m/1.mp3', 'date', '1998', provider='human', level=HUMAN, status='current',
                                 retrieved_at=1.0)])
    ReleaseMetadata(db, FakeMB({R1: release(R1, 'Album One', [[(1, 'Song 1', [])]])})).run()
    assert FactStore(db).current('track', 'C:/m/1.mp3')['date'] == '1998'


def test_an_older_answer_never_overwrites_a_newer_one(db):
    store = FactStore(db)
    store.put_many([Fact('track', 'p', 'isrc', 'USRC17607839', provider='musicbrainz', level=VERIFIED, status='current',
                         retrieved_at=200.0)])
    store.put_many([Fact('track', 'p', 'isrc', 'GBAYE0601498', provider='musicbrainz', level=VERIFIED, status='current',
                         retrieved_at=100.0)])
    assert store.current('track', 'p')['isrc'] == 'USRC17607839'


def test_unapproved_recordings_get_no_facts(db):
    add(db, 'C:/m/1.mp3', 1, status='NEEDS_REVIEW')
    mb = FakeMB({R1: release(R1, 'Album One', [[(1, 'Song 1', [])]])})
    ReleaseMetadata(db, mb).run()
    assert mb.calls == [] and facts(db, 'C:/m/1.mp3') == {}


def test_text_suggestions_never_become_facts(db):
    LibraryRepository(db).save_many([Track('C:/m/1.mp3', 10, '.mp3', 1, 'Song', 'X', 'Album One', '', 'unidentified')])
    with db.write() as connection:
        connection.execute("INSERT INTO fallback_results(path,level,data,created_at) VALUES('C:/m/1.mp3','METADATA_SUGGESTED','{}',1)")
    ReleaseMetadata(db, FakeMB({})).run()
    assert facts(db, 'C:/m/1.mp3') == {}


def test_unicode_album_and_artist_names(db):
    add(db, 'C:/m/1.mp3', 1, album='Ça plane pour moi', artist='Plastic Bertrand', details=[detail(R1, 'Ça Plane Pour Moi')])
    payload = release(R1, 'Ça Plane Pour Moi', [[(1, 'Song 1', [])]], artist='Plastic Bertrand')
    ReleaseMetadata(db, FakeMB({R1: payload})).run()
    f = facts(db, 'C:/m/1.mp3')
    assert f['tracknumber'].status == 'current' and f['album'].value == 'Ça Plane Pour Moi'


# ── failures, restart and scale ──────────────────────────────────────────────

def test_a_missing_release_is_remembered_and_not_asked_again(db):
    add(db, 'C:/m/1.mp3', 1)
    mb = FakeMB({})
    assert ReleaseMetadata(db, mb).run()['not_found'] == 1
    assert ReleaseMetadata(db, mb).run()['requests'] == 0 and mb.calls == [R1]
    assert 'tracknumber' not in facts(db, 'C:/m/1.mp3')


def test_a_rate_limit_or_outage_stores_nothing_and_a_later_run_succeeds(db):
    add(db, 'C:/m/1.mp3', 1)
    busy = FakeMB({}, fail={R1: APIError('Provider answered HTTP 429', retryable=True, status=429, kind='rate_limited')})
    summary = ReleaseMetadata(db, busy).run()
    assert summary['failed'] == 1 and summary['stopped'] == 'rate_limited'
    assert MatchStore(db).get_cache('musicbrainz-release:v1:' + R1) is None and 'tracknumber' not in facts(db, 'C:/m/1.mp3')
    ok = FakeMB({R1: release(R1, 'Album One', [[(1, 'Song 1', [])]])})
    assert ReleaseMetadata(db, ok).run()['requests'] == 1
    assert facts(db, 'C:/m/1.mp3')['tracknumber'].value == '1'


def test_a_malformed_answer_is_not_stored(db):
    add(db, 'C:/m/1.mp3', 1)
    summary = ReleaseMetadata(db, FakeMB({R1: {'id': R2, 'media': []}})).run()
    assert summary['failed'] == 1 and MatchStore(db).get_cache('musicbrainz-release:v1:' + R1) is None


def test_a_cancelled_run_keeps_finished_releases_and_resumes_from_the_cache(db):
    add(db, 'C:/m/1.mp3', 1, album='Album One')
    add(db, 'C:/m/2.mp3', 2, album='Album Two', details=[detail(R2, 'Album Two')])
    releases = {R1: release(R1, 'Album One', [[(1, 'Song 1', [])]]), R2: release(R2, 'Album Two', [[(2, 'Song 2', [])]])}
    first = FakeMB(releases)
    stop = iter([False, True])
    summary = ReleaseMetadata(db, first, should_cancel=lambda: next(stop, True)).run()
    assert summary['cancelled'] is True and len(first.calls) == 1
    second = FakeMB(releases)
    ReleaseMetadata(db, second).run()
    assert second.calls == [r for r in (R1, R2) if r not in first.calls]
    assert facts(db, 'C:/m/1.mp3')['tracknumber'].value == '1' and facts(db, 'C:/m/2.mp3')['tracknumber'].value == '1'


def test_a_cancellation_raised_while_waiting_for_the_rate_limit_stops_cleanly(db):
    add(db, 'C:/m/1.mp3', 1)
    summary = ReleaseMetadata(db, FakeMB({}, fail={R1: OperationCancelled('stop')})).run()
    stored = facts(db, 'C:/m/1.mp3')
    assert summary['cancelled'] is True and 'release_id' not in stored and 'tracknumber' not in stored
    assert stored['recording_id'].value == rec(1)          # needs no request, so it is kept
    assert MatchStore(db).get_cache('musicbrainz-release:v1:' + R1) is None


def test_offline_uses_only_the_cache(db):
    add(db, 'C:/m/1.mp3', 1)
    mb = FakeMB({R1: release(R1, 'Album One', [[(1, 'Song 1', [])]])})
    summary = ReleaseMetadata(db, mb, offline=True).run()
    assert mb.calls == [] and summary['offline_skipped'] == 1
    ReleaseMetadata(db, mb).run()
    ReleaseMetadata(db, FakeMB({}), offline=True).run()
    assert facts(db, 'C:/m/1.mp3')['tracknumber'].value == '1'


def test_one_request_per_distinct_verified_release_for_a_thousand_tracks(db):
    releases = {}
    for album in range(50):
        rid = f'22222222-0000-4000-8000-{album:012d}'
        title = f'Album {album}'
        tracks = []
        for t in range(20):
            n = album * 100 + t + 1
            add(db, f'C:/m/{album}/{t}.mp3', n, album=title, details=[detail(rid, title)])
            tracks.append((n, f'Song {n}', []))
        releases[rid] = release(rid, title, [tracks])
    mb = FakeMB(releases)
    summary = ReleaseMetadata(db, mb).run()
    assert len(mb.calls) == len(set(mb.calls)) == 50 and summary['tracks_enriched'] == 1000


def test_no_music_file_is_read_for_writing_or_changed(db, tmp_path):
    song = tmp_path / 'song.mp3'
    song.write_bytes(b'ID3' + bytes(range(256)) * 40)
    before = hashlib.sha256(song.read_bytes()).hexdigest(), song.stat().st_mtime_ns
    add(db, str(song), 1)
    ReleaseMetadata(db, FakeMB({R1: release(R1, 'Album One', [[(1, 'Song 1', [])]])})).run()
    assert (hashlib.sha256(song.read_bytes()).hexdigest(), song.stat().st_mtime_ns) == before
    assert facts(db, str(song))['tracknumber'].value == '1'
