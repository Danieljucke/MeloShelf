"""Looks up songs waiting in review by the title and artist in their file name, in the background.

Only text is sent: the title and artist read from the file name, to MusicBrainz. Each answer is stored at once, so a
song is never searched twice and a stopped check loses nothing. When a name could be "Artist - Title" or "Title -
Artist", both readings are searched; a reading is kept only when exactly one of them finds a recording. A match found
this way is a suggestion for the person to confirm: it never sorts a song on its own.

A match is "strong" when the title and the artist agree, the length agrees within a few seconds and one recording
clearly leads. Strong matches can be confirmed together in one click.
"""
import dataclasses
import logging
import os
import threading
import time

from meloshelf.application.fallback import FallbackService
from meloshelf.application.fallback_runner import read_duration
from meloshelf.domain.fallback import METADATA_SUGGESTED, UNIDENTIFIED, evaluate_fallback, parse_filename
from meloshelf.domain.name_learning import apply_spelling, clean_title
from meloshelf.infrastructure.fallback_store import FallbackStore
from meloshelf.infrastructure.match_store import MatchStore
from meloshelf.infrastructure.name_lessons import NameLessons

log = logging.getLogger(__name__)
STRONG_SECONDS = 3
MAX_FAILURES = 5          # refused searches in a row before the check rests
PAUSE_SECONDS = 3         # waited after a refusal, longer after each one in a row
COOLDOWN_SECONDS = 60     # how long a resting check leaves the catalogue alone


def readings(name: str, learned: dict) -> list:
    """The ParsedName readings worth searching: the name as split, and swapped. Learned noise and spellings applied."""
    parsed = parse_filename(name)
    if not parsed.artist or not parsed.title:
        return []
    left = apply_spelling(clean_title(parsed.artist, learned['noise']), learned['spelling'])
    right = clean_title(parsed.title, learned['noise'])
    swapped_artist = apply_spelling(right, learned['spelling'])
    return [('artist_title', dataclasses.replace(parsed, artist=left, title=right)),
            ('title_artist', dataclasses.replace(parsed, artist=swapped_artist, title=left, version_terms=()))]


def _search_title(title: str) -> str:
    import re
    return re.sub(r'\s*[\(\[][^\)\]]*[\)\]]', '', title).strip() or title


def check_one(path: str, name: str, service, learned: dict, duration_of=None) -> tuple[str, dict] | None:
    """(level, data) for one song, or None when the search could not be done (offline, provider failure)."""
    duration_of = duration_of or read_duration
    found = []
    tried = []
    duration = None
    for order, parsed in readings(name, learned):
        candidates = service.search(_search_title(parsed.title), parsed.artist)
        if candidates is None:
            return None
        if duration is None:
            duration = duration_of(path)
        outcome = evaluate_fallback(parsed, duration, candidates)
        tried.append({'order': order, 'title': parsed.title, 'artist': parsed.artist, 'reason': outcome.reason})
        if outcome.level == METADATA_SUGGESTED:
            found.append((order, outcome))
            if _strong(duration, outcome):
                break               # title, artist and length agree: the swapped reading cannot also, so save the request
    if len(found) != 1:
        reason = 'both readings of the name match a recording' if found else 'no recording matches the name'
        return UNIDENTIFIED, {'reason': reason, 'tried': tried, 'acoustically_verified': False}
    order, outcome = found[0]
    return METADATA_SUGGESTED, {'reason': outcome.reason, 'order': order, 'chosen': outcome.chosen or {},
                                'evidence': list(outcome.evidence), 'strong': _strong(duration, outcome), 'tried': tried,
                                'acoustically_verified': False}


RELEASE_CACHE = 'musicbrainz-release:v1:'


def suggestion_position(client, cache, chosen: dict) -> dict | None:
    """{'release_id', 'release_title', 'date', 'disc', 'track', 'track_total', 'disc_total'} for a suggested recording that is on exactly
    one release and appears there once; None otherwise (several editions, an unknown release, or a recording listed twice)."""
    from meloshelf.domain.release_metadata import parse_release, positions_of
    releases = [r for r in chosen.get('release_ids') or [] if isinstance(r, dict) and r.get('id')]
    ids = list(dict.fromkeys(r['id'] for r in releases))
    if len(ids) != 1 or not chosen.get('recording_id'):
        return None
    payload = cache.get_fresh(RELEASE_CACHE + ids[0])
    if payload is None:
        payload = client.lookup_release(ids[0])
        cache.put_cache(RELEASE_CACHE + ids[0], payload)
    release = parse_release(payload)
    found = positions_of(release, chosen['recording_id']) if release else []
    if len(found) != 1:
        return None
    place = found[0]
    return {'release_id': release['id'], 'release_title': release['title'], 'date': release['date'], 'disc': place['disc'],
            'track': place['track'], 'track_total': place['track_total'], 'disc_total': release['disc_total']}


def _strong(duration, outcome) -> bool:
    remote = (outcome.chosen or {}).get('duration')
    return bool(duration and remote and abs(duration - remote) <= STRONG_SECONDS and not outcome.version_pending)


class NameCheck:
    def __init__(self, database, client_factory, *, enabled=lambda: True):
        """``client_factory()`` returns the MusicBrainz text-search client, or None when none can be made."""
        self.database = database
        self.client_factory = client_factory
        self.enabled = enabled
        self.store = FallbackStore(database)
        self.store_cache = MatchStore(database)
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._progress = {'running': False, 'done': 0, 'total': 0}
        self.pause = PAUSE_SECONDS
        self.cooldown = COOLDOWN_SECONDS
        self._rested_at: float | None = None      # when a refusing catalogue made the last check stop

    def status(self) -> dict:
        with self._lock:
            return dict(self._progress)

    def results(self, paths) -> dict:
        """{path: stored answer} for these songs."""
        return self.store.get_many(paths)

    def ensure(self, songs: list[dict], *, offline: bool = False) -> bool:
        """Start a check of the songs [{'path', 'name'}] that have no answer yet. True when a check is running."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return True
            if offline or not self.enabled():
                return False
            if self._rested_at is not None and time.monotonic() - self._rested_at < self.cooldown:
                return False
            answered = self.store.answered()
            todo = [s for s in songs if s['path'] not in answered and parse_filename(s['name']).artist]
            if not todo:
                return False
            client = self.client_factory()
            if client is None:
                return False
            self._stop.clear()
            self._rested_at = None
            self._progress = {'running': True, 'done': 0, 'total': len(todo)}
            self._thread = threading.Thread(target=self._work, args=(todo, client), name='name-check', daemon=True)
            self._thread.start()
            return True

    def stop(self) -> None:
        self._stop.set()

    def wait(self, timeout: float = 30) -> None:
        thread = self._thread
        if thread is not None:
            thread.join(timeout)

    def _with_position(self, answer, client):
        """Where the suggested recording sits on its release, when that is knowable: only for a strong match found on exactly one
        release, from that release's tracklist (cached, shared with the album facts). Nothing is guessed for several editions."""
        level, data = answer
        chosen = data.get('chosen') or {}
        if level != METADATA_SUGGESTED or not data.get('strong'):
            return answer
        try:
            position = suggestion_position(client, self.store_cache, chosen)
        except Exception:                                    # a position is an extra; the suggestion stands without it
            log.info('position of a suggestion could not be found', exc_info=True)
            position = None
        return (level, {**data, 'position': position}) if position else answer

    def _work(self, todo: list[dict], client) -> None:
        service = FallbackService(self.database, client)
        try:
            learned = NameLessons(self.database).active()
            failures = 0
            for song in todo:
                if self._stop.is_set():
                    break
                if os.path.isfile(song['path']):
                    answer = check_one(song['path'], song['name'], service, learned)
                    if answer is not None:
                        answer = self._with_position(answer, client)
                        self.store.put(song['path'], *answer)
                        failures = 0
                    elif service.last_error not in ('', 'offline'):
                        failures += 1                       # this song stays unanswered and is asked again later
                with self._lock:
                    self._progress['done'] += 1
                if failures >= MAX_FAILURES:
                    log.info('name check resting, the catalogue keeps refusing: %s', service.last_error)
                    with self._lock:
                        self._rested_at = time.monotonic()
                        self._progress['busy'] = True
                    break
                if failures:
                    self._stop.wait(self.pause * failures)
        except Exception:                                           # noqa: BLE001 - the check is a help; never crash the app
            log.exception('name check stopped unexpectedly')
        finally:
            with self._lock:
                self._progress['running'] = False
