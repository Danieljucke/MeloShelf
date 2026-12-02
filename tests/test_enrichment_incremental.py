"""An unchanged library costs (almost) nothing to enrich again, and a change costs only what it touches.

Each album is settled once and remembered by a digest of everything its facts are made from (the files' tags, the stored match
result, a person's choice or typed identity) plus the state of its release answer in the cache. A later run skips every album
whose digest and release answer are unchanged without rebuilding its facts. Synthetic library; fake MusicBrainz; no network.
"""
import json
import time

import pytest

from meloshelf.application import release_metadata as module
from meloshelf.application.release_metadata import ReleaseMetadata
from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.fact_store import FactStore
from meloshelf.infrastructure.match_store import DAY, MatchStore
from meloshelf.infrastructure.music_api import APIError
from test_release_metadata import ART, FakeMB, detail, release, rec

ALBUMS, PER = 24, 5


def rid(a):
    return f'22222222-0000-4000-8000-{a:012d}'


def build(tmp_path, name='lib.sqlite3', albums=ALBUMS):
    """A synthetic library written in one transaction: ``albums`` albums of PER approved songs each."""
    db = Database(tmp_path / name)
    db.initialize()
    payloads = {}
    with db.write() as c:
        for a in range(albums):
            tracks = []
            for t in range(PER):
                n = a * PER + t + 1
                path = f'C:/m/{a}/{t}.mp3'
                c.execute("INSERT INTO tracks(path,size,extension,mtime_ns,title,artist,album,year,status,track_no,disc_no,numbers_indexed)"
                          " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (path, 10, '.mp3', 1, f'Song {n}', f'Artist {a}', f'Album {a}', '', 'tagged',
                                                               None, None, 1))
                candidate = {'recording_id': rec(n), 'title': f'Song {n}', 'artist': f'Artist {a}', 'duration': 200.0,
                             'release_details': [detail(rid(a), f'Album {a}')],
                             'artist_credits': [{'name': f'Artist {a}', 'artist_name': f'Artist {a}', 'mb_artist_id': ART, 'joinphrase': ''}]}
                c.execute("INSERT INTO match_results(path,file_size,file_mtime_ns,status,data,created_at,recording_status) VALUES(?,?,?,?,?,?,?)",
                          (path, 10, 1, 'review', json.dumps({'candidates': [candidate]}), 1, 'AUTO_APPROVED'))
                tracks.append((n, f'Song {n}', []))
            payloads[rid(a)] = release(rid(a), f'Album {a}', [tracks], artist=f'Artist {a}')
    return db, FakeMB(payloads)


class Spy:
    """Counts the work an enrichment run does."""

    def __init__(self, monkeypatch):
        self.facts_for_paths, self.put_calls, self.tracks_built = [], 0, []
        real_for, real_put, real_tracks = FactStore.facts_for, FactStore.put_many, ReleaseMetadata._tracks

        def facts_for(store, kind, keys, db=None):
            if kind == 'track':
                self.facts_for_paths.append(list(keys))
            return real_for(store, kind, keys, db)

        def put_many(store, facts):
            facts = list(facts)
            self.put_calls += 1 if facts else 0
            return real_put(store, facts)

        def tracks(rows):
            self.tracks_built.append(len(rows))
            return real_tracks(rows)
        monkeypatch.setattr(FactStore, 'facts_for', facts_for)
        monkeypatch.setattr(FactStore, 'put_many', put_many)
        monkeypatch.setattr(ReleaseMetadata, '_tracks', staticmethod(tracks))


def snapshot(db):
    with db.read() as c:
        return sorted(tuple(r) for r in c.execute("""SELECT entity_kind, entity_key, field, value, provider, provider_id, level, status
                                                     FROM metadata_facts WHERE field<>'signature'"""))


def test_an_unchanged_library_is_settled_without_rebuilding_any_fact(tmp_path, monkeypatch):
    db, mb = build(tmp_path)
    first = ReleaseMetadata(db, mb).run()
    assert first['albums_processed'] == ALBUMS and first['requests'] == ALBUMS
    spy = Spy(monkeypatch)
    started = time.perf_counter()
    second = ReleaseMetadata(db, mb).run()
    elapsed = time.perf_counter() - started
    assert second['albums_unchanged'] == ALBUMS and second['albums_processed'] == 0 and second['facts_written'] == 0
    assert second['requests'] == 0 and mb.calls == [rid(a) for a in range(ALBUMS)] or len(mb.calls) == ALBUMS
    assert spy.facts_for_paths == [] and spy.put_calls == 0 and spy.tracks_built == [], 'no fact was reconstructed or written'
    assert elapsed < 1.5


def test_one_edited_file_settles_only_its_album(tmp_path, monkeypatch):
    db, mb = build(tmp_path)
    ReleaseMetadata(db, mb).run()
    with db.write() as c:
        c.execute("UPDATE tracks SET year='1999' WHERE path='C:/m/7/3.mp3'")
    spy = Spy(monkeypatch)
    summary = ReleaseMetadata(db, mb).run()
    assert summary['albums_processed'] == 1 and summary['albums_unchanged'] == ALBUMS - 1 and summary['requests'] == 0
    assert spy.tracks_built == [PER] and len(spy.facts_for_paths) == 1 and all('/7/' in p for p in spy.facts_for_paths[0])


def test_a_persons_typed_identity_settles_only_its_album(tmp_path):
    db, mb = build(tmp_path)
    ReleaseMetadata(db, mb).run()
    with db.write() as c:
        c.execute("INSERT INTO manual_identities(path,size,mtime_ns,title,artist,album,created_at) "
                  "VALUES('C:/m/3/1.mp3',10,1,'Mine','Artist 3','My Album',5)")
    summary = ReleaseMetadata(db, mb).run()
    assert summary['albums_processed'] == 1 and summary['albums_unchanged'] == ALBUMS - 1
    assert {f.field: f.value for f in FactStore(db).facts('track', 'C:/m/3/1.mp3') if f.provider == 'human'}['album'] == 'My Album'


def test_a_persons_choice_of_recording_settles_only_its_album(tmp_path):
    db, mb = build(tmp_path)
    ReleaseMetadata(db, mb).run()
    with db.write() as c:
        c.execute("UPDATE match_results SET recording_status='USER_APPROVED', selected_recording_id=? WHERE path='C:/m/5/0.mp3'",
                  (rec(5 * PER + 1),))
    summary = ReleaseMetadata(db, mb).run()
    assert summary['albums_processed'] == 1 and summary['albums_unchanged'] == ALBUMS - 1


def test_a_changed_match_result_settles_its_album_even_within_the_same_second(tmp_path):
    db, mb = build(tmp_path)
    ReleaseMetadata(db, mb).run()
    ms = MatchStore(db)
    row = ms.get_result('C:/m/2/0.mp3')
    row['data']['candidates'][0]['title'] = 'Renamed by a new identification'
    ms.put_result('C:/m/2/0.mp3', row['file_size'], row['file_mtime_ns'], row['status'], row['data'], recording_status='AUTO_APPROVED')
    assert ReleaseMetadata(db, mb).run()['albums_processed'] == 1


def test_after_a_move_only_the_moved_album_is_settled_again_and_from_the_cache(tmp_path, monkeypatch):
    db, mb = build(tmp_path)
    ReleaseMetadata(db, mb).run()
    calls = len(mb.calls)
    with db.write() as c:                                   # what a move does to the library's records
        c.execute("UPDATE tracks SET path=replace(path,'C:/m/9/','D:/Organized/Artist 9/Album 9/') WHERE path LIKE 'C:/m/9/%'")
        c.execute("UPDATE match_results SET path=replace(path,'C:/m/9/','D:/Organized/Artist 9/Album 9/') WHERE path LIKE 'C:/m/9/%'")
    summary = ReleaseMetadata(db, mb).run()
    assert summary['albums_processed'] == 1 and summary['albums_unchanged'] == ALBUMS - 1 and len(mb.calls) == calls
    assert summary['facts_removed'] > 0
    assert FactStore(db).facts('track', 'D:/Organized/Artist 9/Album 9/0.mp3') and not FactStore(db).facts('track', 'C:/m/9/0.mp3')


def test_the_result_is_the_same_as_building_everything_from_scratch(tmp_path):
    db, mb = build(tmp_path)
    ReleaseMetadata(db, mb).run()
    with db.write() as c:
        c.execute("UPDATE tracks SET year='1999', track_no=9 WHERE path='C:/m/7/3.mp3'")
        c.execute("DELETE FROM tracks WHERE path='C:/m/11/0.mp3'")
    ReleaseMetadata(db, mb).run()
    fresh, mb2 = build(tmp_path, 'fresh.sqlite3')
    with fresh.write() as c:
        c.execute("UPDATE tracks SET year='1999', track_no=9 WHERE path='C:/m/7/3.mp3'")
        c.execute("DELETE FROM tracks WHERE path='C:/m/11/0.mp3'")
    ReleaseMetadata(fresh, mb2).run()
    assert snapshot(db) == snapshot(fresh)


def test_there_are_no_duplicate_facts_after_many_runs(tmp_path):
    db, mb = build(tmp_path, albums=8)
    counts = []
    for _ in range(3):
        ReleaseMetadata(db, mb).run()
        with db.read() as c:
            counts.append(c.execute('SELECT COUNT(*) FROM metadata_facts').fetchone()[0])
            assert c.execute("""SELECT COUNT(*) FROM (SELECT 1 FROM metadata_facts GROUP BY entity_kind, entity_key, field, provider
                                HAVING COUNT(*) > 1)""").fetchone()[0] == 0
    assert counts[0] == counts[1] == counts[2]


def test_a_cancelled_run_keeps_the_albums_it_finished_and_the_next_run_does_only_the_rest(tmp_path):
    db, mb = build(tmp_path)
    seen = []

    def cancel():
        seen.append(1)
        return len(seen) > 15

    first = ReleaseMetadata(db, mb, should_cancel=cancel).run()
    assert first['cancelled'] is True and 0 < first['albums_processed'] < ALBUMS
    second = ReleaseMetadata(db, mb).run()
    assert second['albums_unchanged'] == first['albums_processed'] and second['albums_processed'] == ALBUMS - first['albums_processed']
    assert len(mb.calls) == ALBUMS, 'every release was asked about exactly once across both runs'


def test_a_provider_failure_leaves_the_failed_albums_to_a_later_run(tmp_path):
    db, mb = build(tmp_path, albums=10)
    mb.fail = {rid(4): APIError('busy', retryable=True, status=429, kind='rate_limited')}
    first = ReleaseMetadata(db, mb).run()
    assert first['stopped'] == 'rate_limited' and first['albums_processed'] == 4
    mb.fail = {}
    second = ReleaseMetadata(db, mb).run()
    assert second['albums_unchanged'] == 4 and second['albums_processed'] == 6


def test_an_expired_release_answer_is_asked_about_again(tmp_path):
    db, mb = build(tmp_path, albums=3)
    now = [1_000_000.0]
    ReleaseMetadata(db, mb, clock=lambda: now[0]).run()
    with db.write() as c:
        c.execute('UPDATE remote_cache SET created_at=? WHERE cache_key LIKE ?', (int(now[0] - 200 * DAY), 'musicbrainz-release:%'))
    summary = ReleaseMetadata(db, mb, clock=lambda: now[0]).run()
    assert summary['albums_processed'] == 3 and summary['requests'] == 3


def test_a_not_found_answer_is_settled_until_it_expires(tmp_path):
    db, mb = build(tmp_path, albums=2)
    mb.releases.pop(rid(1))
    now = [1_000_000.0]
    ReleaseMetadata(db, mb, clock=lambda: now[0]).run()
    with db.write() as c:                                   # the cache stamps real time; line it up with the test's clock
        c.execute('UPDATE remote_cache SET created_at=? WHERE cache_key LIKE ?', (int(now[0]), 'musicbrainz-release:%'))
    ReleaseMetadata(db, mb, clock=lambda: now[0]).run()     # settles once more against the aligned answer: no request
    calls = len(mb.calls)
    assert ReleaseMetadata(db, mb, clock=lambda: now[0]).run()['albums_unchanged'] == 2 and len(mb.calls) == calls
    now[0] += 8 * DAY
    again = ReleaseMetadata(db, mb, clock=lambda: now[0]).run()
    assert again['requests'] == 1 and len(mb.calls) == calls + 1


def test_an_expired_answer_used_offline_is_refreshed_when_online(tmp_path):
    db, mb = build(tmp_path, albums=2)
    ReleaseMetadata(db, mb).run()
    with db.write() as c:
        c.execute('UPDATE remote_cache SET created_at=? WHERE cache_key LIKE ?', (1, 'musicbrainz-release:%'))
        c.execute("DELETE FROM metadata_facts WHERE field='signature'")
    ReleaseMetadata(db, FakeMB({}), offline=True).run()            # settled offline from the expired answer
    online = ReleaseMetadata(db, mb).run()
    assert online['requests'] == 2


def test_albums_that_left_the_library_forget_their_marker(tmp_path):
    db, mb = build(tmp_path, albums=4)
    ReleaseMetadata(db, mb).run()
    with db.write() as c:
        c.execute("DELETE FROM tracks WHERE path LIKE 'C:/m/2/%'")
    ReleaseMetadata(db, mb).run()
    with db.read() as c:
        assert c.execute("SELECT COUNT(*) FROM metadata_facts WHERE field='signature'").fetchone()[0] == 3


def test_a_new_scheme_settles_every_album_once_more(tmp_path, monkeypatch):
    db, mb = build(tmp_path, albums=3)
    ReleaseMetadata(db, mb).run()
    monkeypatch.setattr(module, 'SCHEME', 'settle-v2')
    assert ReleaseMetadata(db, mb).run()['albums_processed'] == 3


def test_memory_follows_the_largest_album_not_the_library(tmp_path, monkeypatch):
    db, mb = build(tmp_path)
    spy = Spy(monkeypatch)
    ReleaseMetadata(db, mb).run()
    assert max(spy.tracks_built) == PER and len(spy.tracks_built) == ALBUMS


def test_facts_are_committed_in_large_batches_not_one_transaction_per_album(tmp_path, monkeypatch):
    db, mb = build(tmp_path)
    spy = Spy(monkeypatch)
    ReleaseMetadata(db, mb).run()
    assert spy.put_calls <= 1 + (ALBUMS * PER * 11) // module.FLUSH_FACTS + 1


def test_a_first_pass_over_a_few_thousand_tracks_stays_fast(tmp_path):
    db, mb = build(tmp_path, albums=250)                       # 1,500 tracks
    started = time.perf_counter()
    ReleaseMetadata(db, mb).run()
    first = time.perf_counter() - started
    started = time.perf_counter()
    ReleaseMetadata(db, mb).run()
    second = time.perf_counter() - started
    assert first < 25 and second < 1.0 and second < first / 5


# ── bounded work and quiet startup ───────────────────────────────────────────

def test_a_run_makes_at_most_its_budget_of_requests_and_the_next_run_continues(tmp_path):
    db, mb = build(tmp_path, albums=10)
    first = ReleaseMetadata(db, mb, max_requests=3).run()
    assert first['requests'] == 3 and first['limited'] is True and first['albums_processed'] == 3
    second = ReleaseMetadata(db, mb, max_requests=3).run()
    assert second['requests'] == 3 and second['albums_unchanged'] == 3 and len(mb.calls) == 6
    while ReleaseMetadata(db, mb, max_requests=3).run().get('limited'):
        pass
    assert len(mb.calls) == 10 and ReleaseMetadata(db, mb, max_requests=3).run()['albums_unchanged'] == 10


def test_a_limited_run_does_not_forget_albums_it_has_not_reached(tmp_path):
    db, mb = build(tmp_path, albums=6)
    ReleaseMetadata(db, mb, max_requests=2).run()
    with db.read() as c:
        assert c.execute("SELECT COUNT(*) FROM metadata_facts WHERE field='signature'").fetchone()[0] == 2
    ReleaseMetadata(db, mb, max_requests=2).run()
    with db.read() as c:
        assert c.execute("SELECT COUNT(*) FROM metadata_facts WHERE field='signature'").fetchone()[0] == 4


def test_the_enrichment_and_the_name_check_share_the_one_musicbrainz_budget():
    from meloshelf.infrastructure.music_api import MusicBrainzClient, provider_limiter
    first, second = MusicBrainzClient('MeloShelf-tests/1 (dev@example.org)'), MusicBrainzClient('MeloShelf-tests/1 (dev@example.org)')
    assert first.limiter is second.limiter is provider_limiter('musicbrainz') and provider_limiter('musicbrainz').interval >= 1.0
