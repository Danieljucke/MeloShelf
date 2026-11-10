"""Strictly read-only fingerprint and catalog lookups. Never upload audio files."""
from collections.abc import Callable
from dataclasses import dataclass
import json
import random
import re
import time
from threading import Lock
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

RETRYABLE_STATUS = frozenset({408, 429, 500, 502, 503, 504})


class APIError(RuntimeError):
    """A provider request failed. ``retryable`` tells transient from permanent failures."""

    def __init__(self, message: str, *, retryable: bool = False, status: int | None = None,
                 retry_after: float | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.status = status
        self.retry_after = retry_after


class OperationCancelled(Exception):
    """The user stopped the work; not a provider failure."""


@dataclass(frozen=True)
class RecordingCandidate:
    recording_id: str
    title: str
    artist: str
    acoustid_score: float
    releases: tuple[str, ...] = ()
    duration: float | None = None
    release_details: tuple[dict, ...] = ()


class RateLimiter:
    """At most one request per interval, shared by every thread using the instance."""

    def __init__(self, interval: float, *, clock=time.monotonic, sleeper=time.sleep):
        self.interval = max(0.0, interval)
        self.clock = clock
        self.sleeper = sleeper
        self._next = None
        self._lock = Lock()

    def reserve(self) -> float:
        """Book the next free slot and return how long the caller must wait for it."""
        with self._lock:
            now = self.clock()
            slot = now if self._next is None or self._next < now else self._next
            self._next = slot + self.interval
            return slot - now

    def defer(self, seconds: float) -> None:
        """Push every later request back, e.g. after the provider answered 429."""
        with self._lock:
            earliest = self.clock() + max(0.0, seconds)
            if self._next is None or self._next < earliest:
                self._next = earliest

    def wait(self, should_cancel: Callable[[], bool] | None = None) -> None:
        delay = self.reserve()  # the lock is released before sleeping
        if delay > 0:
            self.sleeper(delay)
        if should_cancel and should_cancel():
            raise OperationCancelled('Cancelled while waiting for the rate limit')


_PROVIDER_INTERVALS = {'acoustid': 1 / 3, 'musicbrainz': 1.1}
_provider_limiters: dict[str, RateLimiter] = {}
_provider_guard = Lock()


def provider_limiter(provider: str) -> RateLimiter:
    """The process-wide limiter of a provider, so concurrent workers share one budget."""
    with _provider_guard:
        if provider not in _provider_limiters:
            _provider_limiters[provider] = RateLimiter(_PROVIDER_INTERVALS[provider])
        return _provider_limiters[provider]


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 4
    base_delay: float = 1.0
    max_delay: float = 30.0
    max_retry_after: float = 120.0
    sleeper: Callable[[float], None] = time.sleep
    rng: Callable[[], float] = random.random

    def delay_before(self, attempt: int, retry_after: float | None) -> float:
        """Exponential backoff with jitter in [50%, 100%], never below Retry-After."""
        backoff = min(self.max_delay, self.base_delay * 2 ** (attempt - 1))
        return max(backoff * (0.5 + self.rng() / 2), retry_after or 0.0)


def call_with_retry(operation, policy: RetryPolicy, *, should_cancel=None, on_throttle=None):
    """Run ``operation``; retry transient APIErrors only, within the policy's bounds."""
    for attempt in range(1, policy.max_attempts + 1):
        if should_cancel and should_cancel():
            raise OperationCancelled('Cancelled before the request was sent')
        try:
            return operation()
        except APIError as exc:
            if not exc.retryable or attempt == policy.max_attempts:
                raise
            if exc.retry_after is not None and exc.retry_after > policy.max_retry_after:
                raise APIError(f'{exc} (provider asked to wait {exc.retry_after:.0f} s; giving up)',
                               status=exc.status, retry_after=exc.retry_after) from exc
            delay = policy.delay_before(attempt, exc.retry_after)
            if exc.status == 429 and on_throttle:
                on_throttle(delay)
            policy.sleeper(delay)
    raise AssertionError('unreachable')


def _parse_retry_after(value) -> float | None:
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return None
    return seconds if seconds >= 0 else None


def _request_json(url, *, data=None, headers=None, timeout=15):
    req = Request(url, data=data, headers=headers or {}, method='POST' if data is not None else 'GET')
    try:
        with urlopen(req, timeout=timeout) as response:
            raw = response.read(3_000_001)
    except HTTPError as exc:
        raise APIError(f'Provider answered HTTP {exc.code}', retryable=exc.code in RETRYABLE_STATUS,
                       status=exc.code, retry_after=_parse_retry_after(exc.headers.get('Retry-After'))) from exc
    except OSError as exc:  # URLError, timeouts, resets, DNS failures
        raise APIError(f'Network error: {type(exc).__name__}: {exc}', retryable=True) from exc
    if len(raw) > 3_000_000:
        raise APIError('API response too large')
    try:
        return json.loads(raw.decode('utf-8'))
    except (ValueError, UnicodeDecodeError) as exc:
        raise APIError('Provider returned a malformed response') from exc


class _ProviderClient:
    provider = ''

    def __init__(self, *, transport, limiter, retry, timeout, should_cancel):
        self.transport = transport
        self.limiter = limiter or provider_limiter(self.provider)
        self.retry = retry or RetryPolicy()
        self.timeout = timeout
        self.should_cancel = should_cancel

    def _send(self, url, **request):
        def attempt():
            self.limiter.wait(self.should_cancel)
            return self.transport(url, timeout=self.timeout, **request)
        return call_with_retry(attempt, self.retry, should_cancel=self.should_cancel,
                               on_throttle=self.limiter.defer)


class AcoustIDClient(_ProviderClient):
    ENDPOINT = 'https://api.acoustid.org/v2/lookup'
    AUTH_ERROR_CODES = frozenset({4, 5, 6})  # invalid API key / user key / client version
    provider = 'acoustid'

    def __init__(self, client_key: str, *, transport=_request_json, limiter=None, retry=None,
                 timeout: float = 20, should_cancel=None):
        if not client_key or not client_key.strip():
            raise ValueError('AcoustID application client key is required')
        self.client_key = client_key.strip()
        super().__init__(transport=transport, limiter=limiter, retry=retry, timeout=timeout,
                         should_cancel=should_cancel)

    def lookup(self, fingerprint: str, duration: int) -> list[RecordingCandidate]:
        data = urlencode({'client':self.client_key,'fingerprint':fingerprint,'duration':duration,
                          'meta':'recordings','format':'json'}).encode('utf-8')
        payload = self._send(self.ENDPOINT, data=data, headers={'Content-Type':'application/x-www-form-urlencoded',
                                          'User-Agent':'MeloShelf/0.2 (local music organizer)'})
        if not isinstance(payload, dict) or payload.get('status') != 'ok' or not isinstance(payload.get('results'), list):
            error = payload.get('error') if isinstance(payload, dict) and isinstance(payload.get('error'), dict) else {}
            if error.get('code') in self.AUTH_ERROR_CODES:
                raise APIError(f"AcoustID rejected the API key: {error.get('message', 'invalid key')}", status=401)
            raise APIError(f"Invalid AcoustID response{': ' + str(error['message']) if error.get('message') else ''}")
        candidates = {}
        for match in payload['results']:
            if not isinstance(match, dict):
                continue
            score = max(0.0,min(1.0,float(match.get('score',0))))
            for rec in match.get('recordings',[]) or []:
                if not isinstance(rec,dict) or not isinstance(rec.get('id'),str):
                    continue
                artists = rec.get('artists') or []
                name = ', '.join(a.get('name','') for a in artists if isinstance(a,dict) and a.get('name'))
                length = rec.get('duration')
                item = RecordingCandidate(rec['id'],str(rec.get('title','')),name,score,
                                          duration=float(length) if isinstance(length,(int,float)) and length>0 else None)
                if item.recording_id not in candidates or score > candidates[item.recording_id].acoustid_score:
                    candidates[item.recording_id] = item
        return sorted(candidates.values(),key=lambda c:c.acoustid_score,reverse=True)


class MusicBrainzClient(_ProviderClient):
    ROOT = 'https://musicbrainz.org/ws/2/recording/'
    UUID = re.compile(r'^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$', re.I)
    provider = 'musicbrainz'

    def __init__(self, user_agent: str, *, transport=_request_json, limiter=None, retry=None,
                 timeout: float = 20, should_cancel=None):
        if not user_agent or not user_agent.strip():
            raise ValueError('A meaningful MusicBrainz User-Agent with application contact is required')
        self.user_agent = user_agent.strip()
        super().__init__(transport=transport, limiter=limiter, retry=retry, timeout=timeout,
                         should_cancel=should_cancel)

    def lookup_recording(self, recording_id: str) -> dict:
        if not self.UUID.fullmatch(recording_id):
            raise ValueError('Invalid MusicBrainz recording ID')
        payload = self._send(self.ROOT + recording_id + '?' + urlencode({'inc':'artist-credits+releases+release-groups','fmt':'json'}),
                             headers={'User-Agent':self.user_agent,'Accept':'application/json'})
        if not isinstance(payload,dict) or payload.get('id','').lower()!=recording_id.lower():
            raise APIError('Invalid MusicBrainz recording response')
        return payload
