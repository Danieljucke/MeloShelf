"""The provider answer cache (remote_cache): each kind of answer has its own life, definitive 'not found' answers live
shorter than real ones, failures are never stored, and the table stays within a bound. Older entries stay usable
offline. Synthetic data only.
"""
import pytest

from meloshelf.application.fallback import FallbackService
from meloshelf.application.recognition import RecognitionService
from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.fingerprint import Fingerprint
from meloshelf.infrastructure.match_store import DAY, MatchStore, ttl_for
from meloshelf.infrastructure.music_api import APIError, RecordingCandidate

NOW = 1_000_000_000.0


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / 'lib.sqlite3')
    database.initialize()
    return database


def age(db, key, days):
    with db.write() as connection:
        connection.execute('UPDATE remote_cache SET created_at=? WHERE cache_key=?', (int(NOW - days * DAY), key))


def test_each_kind_of_answer_has_its_own_life():
    assert ttl_for('fingerprint:v1:x', {'fingerprint': 'f'}) is None            # derived locally; never expires
    assert ttl_for('acoustid:v1:x', [{'recording_id': 'r'}]) == 180 * DAY
    assert ttl_for('acoustid:v1:x', []) == 30 * DAY                             # "no match" is re-asked sooner
    assert ttl_for('musicbrainz:v1:x', {'id': 'r'}) == 90 * DAY
    assert ttl_for('musicbrainz-release:v1:x', {'id': 'r'}) == 90 * DAY
    assert ttl_for('musicbrainz-release:v1:x', {'__not_found__': True}) == 7 * DAY
    assert ttl_for('mb-text-search:v1:x', [{'recording_id': 'r'}]) == 30 * DAY
    assert ttl_for('mb-text-search:v1:x', []) == 7 * DAY
    assert ttl_for('something-else', {}) is None                                # unknown kinds keep the old behaviour


def test_a_fresh_entry_is_returned_and_an_expired_one_is_not(db):
    store = MatchStore(db)
    store.put_cache('musicbrainz:v1:r', {'id': 'r'})
    age(db, 'musicbrainz:v1:r', 89)
    assert store.get_fresh('musicbrainz:v1:r', now=NOW) == {'id': 'r'}
    age(db, 'musicbrainz:v1:r', 91)
    assert store.get_fresh('musicbrainz:v1:r', now=NOW) is None
    assert store.get_cache('musicbrainz:v1:r') == {'id': 'r'}          # still there for offline use


def test_pruning_drops_expired_entries_then_the_oldest_but_never_fingerprints(db):
    store = MatchStore(db)
    for i in range(6):
        store.put_cache(f'musicbrainz:v1:{i}', {'id': i})
        age(db, f'musicbrainz:v1:{i}', 10 + i)
    store.put_cache('musicbrainz:v1:old', {'id': 'old'})
    age(db, 'musicbrainz:v1:old', 200)
    store.put_cache('fingerprint:v1:f', {'fingerprint': 'x', 'duration': 1})
    age(db, 'fingerprint:v1:f', 5000)
    removed = store.prune_cache(max_rows=4, now=NOW)
    with db.read() as connection:
        keys = {r[0] for r in connection.execute('SELECT cache_key FROM remote_cache')}
    assert 'fingerprint:v1:f' in keys and 'musicbrainz:v1:old' not in keys
    assert keys - {'fingerprint:v1:f'} == {'musicbrainz:v1:0', 'musicbrainz:v1:1', 'musicbrainz:v1:2'}
    assert removed == 4


def test_pruning_runs_by_itself_after_many_writes(db, monkeypatch):
    import meloshelf.infrastructure.match_store as match_store
    monkeypatch.setattr(match_store, 'PRUNE_EVERY', 3)
    monkeypatch.setattr(match_store, 'MAX_CACHE_ROWS', 2)
    monkeypatch.setattr(match_store, '_writes_since_prune', 0)       # the counter is per process; start this test at zero
    store = MatchStore(db)
    for i in range(3):
        store.put_cache(f'musicbrainz:v1:{i}', {'id': i})
    with db.read() as connection:
        assert connection.execute('SELECT COUNT(*) FROM remote_cache').fetchone()[0] <= 2


class Search:
    def __init__(self, answer=None, error=None):
        self.answer, self.error, self.calls = answer, error, 0

    def search_recordings(self, title, artist='', *, limit=5):
        self.calls += 1
        if self.error:
            raise self.error
        return self.answer


def test_text_search_reuses_a_fresh_answer_and_refreshes_an_expired_one(db):
    client = Search(answer=[{'recording_id': 'r1'}])
    service = FallbackService(db, client)
    service.search('Song', 'Artist')
    service.search('Song', 'Artist')
    assert client.calls == 1
    with db.write() as connection:
        connection.execute('UPDATE remote_cache SET created_at=0')
    client.answer = [{'recording_id': 'r2'}]
    assert service.search('Song', 'Artist') == [{'recording_id': 'r2'}] and client.calls == 2


def test_a_rate_limit_is_never_stored_and_an_expired_answer_is_used_meanwhile(db):
    FallbackService(db, Search(answer=[{'recording_id': 'r1'}])).search('Song', 'Artist')
    with db.write() as connection:
        connection.execute('UPDATE remote_cache SET created_at=0')
    busy = Search(error=APIError('Provider answered HTTP 429', retryable=True, status=429, kind='rate_limited'))
    service = FallbackService(db, busy)
    assert service.search('Song', 'Artist') == [{'recording_id': 'r1'}] and service.last_error == 'rate_limited'
    with db.read() as connection:
        assert connection.execute('SELECT created_at FROM remote_cache').fetchone()[0] == 0   # not refreshed by a failure


def test_an_outage_with_nothing_cached_answers_nothing_and_stores_nothing(db):
    service = FallbackService(db, Search(error=APIError('down', retryable=True, status=503, kind='provider_error')))
    assert service.search('Song', 'Artist') is None
    with db.read() as connection:
        assert connection.execute('SELECT COUNT(*) FROM remote_cache').fetchone()[0] == 0


class Acoustid:
    def __init__(self):
        self.calls = 0

    def lookup(self, fingerprint, duration):
        self.calls += 1
        return [RecordingCandidate('rec-1', 'Song', 'Artist', 0.9)]


def test_offline_recognition_uses_an_expired_acoustid_answer(db):
    store = MatchStore(db)
    online = RecognitionService(None, Acoustid(), None, store)
    print_ = Fingerprint('AQAA', 200)
    assert online._lookup(print_)[0].recording_id == 'rec-1'
    with db.write() as connection:
        connection.execute('UPDATE remote_cache SET created_at=0')
    offline = RecognitionService(None, None, None, store, offline=True)
    assert offline._lookup(print_)[0].recording_id == 'rec-1'
    again = Acoustid()
    assert RecognitionService(None, again, None, store)._lookup(print_)[0].recording_id == 'rec-1' and again.calls == 1


def test_no_client_key_reaches_a_cache_key(db):
    from meloshelf.infrastructure.music_api import AcoustIDClient
    secret = 'SECRET-KEY-123'
    client = AcoustIDClient(secret, transport=lambda url, **kw: {'status': 'ok', 'results': []},
                            limiter=type('L', (), {'wait': lambda self, c=None: None, 'defer': lambda self, s: None})())
    RecognitionService(None, client, None, MatchStore(db))._lookup(Fingerprint('AQAA', 200))
    with db.read() as connection:
        rows = connection.execute('SELECT cache_key, data FROM remote_cache').fetchall()
    assert rows and all(secret not in r[0] and secret not in r[1] for r in rows)
