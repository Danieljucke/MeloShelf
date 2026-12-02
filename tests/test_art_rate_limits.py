"""Optional artwork providers share one request budget each, across client instances and concurrent workers.

Before, every client built its own limiter, and ``AppConfig.art_clients()`` builds new clients for each pass, so a large run could
fire as fast as the network allowed. Now each provider has one limiter for the process (registry in infrastructure.music_api),
independent of the others. A 429 with Retry-After pushes every later request of that provider back; a rate limit is an error
that is retried within the budget and never stored as "no image"; a cancelled job stops waiting within a fraction of a second.
Synthetic transports only; nothing contacts a service.
"""
import threading
import time
import urllib.error
from email.message import Message

import pytest

from meloshelf.application.artist_photos import ArtistPhotoService
from meloshelf.domain.artist_identity import ArtistCandidate, decide_link
from meloshelf.domain.models import Track
from meloshelf.infrastructure import music_api
from meloshelf.infrastructure.art_sources import AudioDbClient, FanartClient
from meloshelf.infrastructure.artist_identity_store import ArtistLinks
from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.music_api import (APIError, OperationCancelled, RateLimiter, RetryPolicy, provider_limiter,
                                                sleep_interruptibly)
from meloshelf.infrastructure.repository import LibraryRepository

MB = 'cc2c9c3c-b7bc-4b8b-84d8-4fbd8779e493'
JPEG = bytes.fromhex('ffd8ffe000104a46494600') + bytes([7]) * 80 + bytes.fromhex('ffd9')
NO_RETRY_SLEEP = RetryPolicy(max_attempts=3, base_delay=0.01, max_delay=0.02, sleeper=time.sleep)


@pytest.fixture
def quick_providers(monkeypatch):
    """Short intervals so the spacing is measurable in milliseconds; a clean registry before and after."""
    monkeypatch.setitem(music_api._PROVIDER_INTERVALS, 'fanart.tv', 0.05)
    monkeypatch.setitem(music_api._PROVIDER_INTERVALS, 'theaudiodb', 0.05)
    monkeypatch.setitem(music_api._PROVIDER_INTERVALS, 'coverartarchive', 0.05)
    for name in ('fanart.tv', 'theaudiodb', 'coverartarchive'):
        music_api._provider_limiters.pop(name, None)
    yield
    for name in ('fanart.tv', 'theaudiodb', 'coverartarchive'):
        music_api._provider_limiters.pop(name, None)


class Stamps:
    def __init__(self, status=None):
        self.times, self.lock, self.status = [], threading.Lock(), status or []

    def __call__(self, url, headers=None, **kw):
        with self.lock:
            self.times.append(time.monotonic())
        if self.status:
            outcome = self.status.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
        return {'mbid_id': MB, 'artistthumb': [{'url': 'https://assets.fanart.tv/a.jpg', 'likes': '1'}]}


def gaps(times):
    ordered = sorted(times)
    return [b - a for a, b in zip(ordered, ordered[1:])]


def test_every_client_of_a_provider_uses_the_same_limiter(quick_providers):
    first, second = FanartClient('k'), FanartClient('k', client_key='personal')
    assert first.limiter is second.limiter is provider_limiter('fanart.tv')
    assert AudioDbClient('premium-key-1').limiter is provider_limiter('theaudiodb')
    assert provider_limiter('fanart.tv') is not provider_limiter('theaudiodb')


def test_clients_rebuilt_by_the_configuration_keep_sharing_the_budget(quick_providers, tmp_path):
    from meloshelf.application.config import AppConfig
    from meloshelf.infrastructure.match_store import MatchStore
    from meloshelf.infrastructure.secrets import MemorySecretStore
    database = Database(tmp_path / 'lib.sqlite3')
    database.initialize()
    config = AppConfig(MatchStore(database), MemorySecretStore(), env={})
    config.set_art_sources({'fanart': True})
    config.set_art_key('fanart_project_key', 'project-key-123')
    first, second = config.art_clients(), config.art_clients()
    assert first and first[0] is not second[0] and first[0].limiter is second[0].limiter


def test_concurrent_requests_through_many_clients_stay_spaced(quick_providers):
    stamps = Stamps()
    clients = [FanartClient('k', transport=lambda url, headers=None, s=stamps: s(url, headers), retry=NO_RETRY_SLEEP) for _ in range(4)]

    def worker(client):
        for _ in range(3):
            client._json('https://webservice.fanart.tv/v3/music/' + MB)

    threads = [threading.Thread(target=worker, args=(c,)) for c in clients]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=15)
    assert len(stamps.times) == 12
    assert min(gaps(stamps.times)) >= 0.035, f'requests fired {min(gaps(stamps.times)) * 1000:.0f} ms apart'


def test_providers_do_not_wait_for_each_other(quick_providers, monkeypatch):
    monkeypatch.setitem(music_api._PROVIDER_INTERVALS, 'fanart.tv', 0.4)
    monkeypatch.setitem(music_api._PROVIDER_INTERVALS, 'theaudiodb', 0.4)
    music_api._provider_limiters.pop('fanart.tv', None)
    music_api._provider_limiters.pop('theaudiodb', None)
    fan, audio = Stamps(), Stamps()
    a = FanartClient('k', transport=lambda url, headers=None: fan(url, headers))
    b = AudioDbClient('premium-key-1', transport=lambda url, headers=None: audio(url, headers))
    a._json('https://webservice.fanart.tv/v3/music/' + MB)       # use up the first slot of each
    b._json('https://www.theaudiodb.com/api/v1/json/premium-key-1/artist-mb.php?i=' + MB)
    started = time.monotonic()
    t1 = threading.Thread(target=a._json, args=('https://webservice.fanart.tv/v3/music/' + MB,))
    t2 = threading.Thread(target=b._json, args=('https://www.theaudiodb.com/api/v1/json/premium-key-1/artist-mb.php?i=' + MB,))
    t1.start(); t2.start(); t1.join(5); t2.join(5)
    elapsed = time.monotonic() - started
    assert 0.3 <= elapsed < 0.7, 'both waited their own 0.4 s together, not one after the other'


def test_a_429_with_retry_after_holds_back_every_client_of_that_provider(quick_providers):
    stamps = Stamps(status=[APIError('Provider answered HTTP 429', retryable=True, status=429, retry_after=0.3, kind='rate_limited')])
    one = FanartClient('k', transport=lambda url, headers=None: stamps(url, headers), retry=NO_RETRY_SLEEP)
    other = FanartClient('k', transport=lambda url, headers=None: stamps(url, headers), retry=NO_RETRY_SLEEP)
    results = []
    t = threading.Thread(target=lambda: results.append(one._json('https://webservice.fanart.tv/v3/music/' + MB)))
    t.start()
    time.sleep(0.1)                                           # the 429 has been answered; the other worker arrives meanwhile
    other._json('https://webservice.fanart.tv/v3/music/' + MB)
    t.join(5)
    first_429, others = stamps.times[0], sorted(stamps.times[1:])
    assert others[0] - first_429 >= 0.28, 'no request was sent to the provider before its Retry-After had passed'
    assert len(stamps.times) == 3 and results


def test_a_retry_after_longer_than_the_cap_gives_up_instead_of_waiting(quick_providers):
    stamps = Stamps(status=[APIError('Provider answered HTTP 429', retryable=True, status=429, retry_after=600, kind='rate_limited')])
    client = FanartClient('k', transport=lambda url, headers=None: stamps(url, headers), retry=NO_RETRY_SLEEP)
    started = time.monotonic()
    with pytest.raises(APIError) as caught:
        client._json('https://webservice.fanart.tv/v3/music/' + MB)
    assert time.monotonic() - started < 2 and caught.value.status == 429 and len(stamps.times) == 1


def test_a_download_rate_limit_is_retried_within_the_budget(quick_providers):
    headers = Message()
    headers['Retry-After'] = '0.2'
    calls = []

    def fetch(url):
        calls.append(time.monotonic())
        if len(calls) == 1:
            raise urllib.error.HTTPError(url, 429, 'Too Many Requests', headers, None)
        return 'image/jpeg', JPEG

    client = FanartClient('k', fetch=fetch, retry=NO_RETRY_SLEEP)
    declared, data = client.download('https://assets.fanart.tv/a.jpg')
    assert data == JPEG and calls[1] - calls[0] >= 0.19


def test_a_download_outage_is_an_api_error_not_a_missing_image(quick_providers):
    def fetch(url):
        raise urllib.error.HTTPError(url, 503, 'Unavailable', Message(), None)

    client = FanartClient('k', fetch=fetch, retry=RetryPolicy(max_attempts=2, base_delay=0.01, max_delay=0.01))
    with pytest.raises(APIError) as caught:
        client.download('https://assets.fanart.tv/a.jpg')
    assert caught.value.retryable and caught.value.status == 503


@pytest.fixture
def library(tmp_path):
    database = Database(tmp_path / 'lib.sqlite3')
    database.initialize()
    LibraryRepository(database).save_many([Track('/k.mp3', 1, '.mp3', 1, 'T', 'Kygo', 'A', '', 'tagged')])
    ArtistLinks(database).record('Kygo', decide_link('Kygo', [ArtistCandidate(MB, 'Kygo', 100)]), looked_up_at=1.0)
    return database


class Flaky:
    name = 'fanart.tv'

    def __init__(self, error=None):
        self.error, self.calls = error, 0

    def artist_thumb(self, mb_id):
        self.calls += 1
        if self.error:
            raise self.error
        return {'provider': self.name, 'url': 'https://assets.fanart.tv/a.jpg', 'source_url': 'https://fanart.tv/artist/' + mb_id,
                'license': 'fanart.tv community', 'author': 'fanart.tv community', 'terms_url': '', 'embeddable': False}

    def download(self, url):
        return 'image/jpeg', JPEG


class NoWiki:
    def find(self, mb_id):
        return {'status': 'none', 'reason': 'no image'}


def test_a_rate_limited_photo_request_is_not_stored_as_missing_and_a_later_pass_succeeds(library, tmp_path):
    busy = Flaky(APIError('Provider answered HTTP 429', retryable=True, status=429, kind='rate_limited'))
    first = ArtistPhotoService(library, tmp_path / 'p', NoWiki(), extras=[busy])
    assert first.ensure(MB)['status'] == 'failed'
    with library.read() as db:
        assert db.execute('SELECT COUNT(*) FROM artist_images').fetchone()[0] == 0
    later = ArtistPhotoService(library, tmp_path / 'p', NoWiki(), extras=[Flaky()])
    assert later.ensure(MB)['status'] == 'available'


# ── cancellation and the other budgets ───────────────────────────────────────

def test_cancelling_interrupts_a_long_wait_within_a_fraction_of_a_second():
    limiter = RateLimiter(0)
    limiter.defer(30)
    flag = threading.Event()
    threading.Timer(0.1, flag.set).start()
    started = time.monotonic()
    with pytest.raises(OperationCancelled):
        limiter.wait(flag.is_set)
    assert time.monotonic() - started < 1.0


def test_a_wait_without_a_cancel_check_is_one_sleep():
    slept = []
    sleep_interruptibly(slept.append, 3.0)
    assert slept == [3.0]


def test_a_cancel_check_cuts_a_wait_into_slices_and_stops_at_the_first_cancel():
    slept = []
    sleep_interruptibly(slept.append, 1.0, lambda: False)
    assert len(slept) == 4 and abs(sum(slept) - 1.0) < 1e-9
    slept.clear()
    with pytest.raises(OperationCancelled):
        sleep_interruptibly(slept.append, 60.0, lambda: True)
    assert len(slept) == 1


def test_the_retry_backoff_is_also_interruptible():
    sleeps, cancelled = [], []

    def operation():
        raise APIError('down', retryable=True, status=503)

    policy = RetryPolicy(max_attempts=4, base_delay=5.0, max_delay=30.0, sleeper=lambda s: (sleeps.append(s), cancelled.append(True)))
    with pytest.raises(OperationCancelled):
        music_api.call_with_retry(operation, policy, should_cancel=lambda: bool(cancelled))
    assert len(sleeps) == 1 and sleeps[0] <= 0.25


def test_wikimedia_and_cover_art_archive_have_their_own_shared_budgets():
    from meloshelf.infrastructure import wikimedia
    assert wikimedia._wikimedia_limiter is provider_limiter('wikimedia')
    assert provider_limiter('coverartarchive').interval > 0 and provider_limiter('coverartarchive') is not provider_limiter('musicbrainz')


def test_cover_art_archive_fetches_share_the_budget_and_a_busy_answer_defers_it(quick_providers, monkeypatch):
    from meloshelf.infrastructure import artwork
    headers = Message()
    headers['Retry-After'] = '0.3'

    def refuse(request, allowed, timeout=20):
        raise urllib.error.HTTPError(request.full_url, 503, 'Busy', headers, None)

    monkeypatch.setattr(artwork, 'open_restricted', refuse)
    with pytest.raises(OSError):
        artwork.fetch_from_archive('https://coverartarchive.org/release/' + MB + '/front-500')
    started = time.monotonic()
    provider_limiter('coverartarchive').wait()
    assert time.monotonic() - started >= 0.2, 'later cover requests wait out the Retry-After too'
