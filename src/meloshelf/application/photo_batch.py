"""Fetch artist photographs for every verified artist, in one cancellable, restartable background pass.

Why photographs never appeared on their own: fetching only ever happened when a person pressed a button for one artist,
and the lookup keys were whole credit strings ("Kygo, Selena Gomez"), which MusicBrainz cannot link to one artist. Names are
now the canonical primary artists, and this pass fetches a licensed photograph for each artist whose identity is verified.

Permanent answers (no photograph, a licence that does not allow reuse, an unusable image) are stored until the source
changes or a missing result expires. Transient failures are deferred and retried within a bounded budget. Consecutive
provider failures trigger a cooldown, then the pass resumes; a sustained outage stops without caching a false negative.
"""
import logging
import threading
import time
from collections import deque

log = logging.getLogger(__name__)

SETTING = 'photo_batch'
IDLE = {'state': 'idle', 'done': 0, 'total': 0, 'counts': {}, 'updated_at': None}
CONSECUTIVE_FAILURES = 2
MAX_OUTAGE_WINDOWS = 3
MAX_ARTIST_ATTEMPTS = 3


class PhotoBatch:
    def __init__(self, store, repo, photos, *, identity_client=None, identity_busy=lambda: False, clock=time.time):
        self.store, self.repo, self.photos, self.clock = store, repo, photos, clock
        self.identity_client = identity_client
        self.identity_busy = identity_busy
        self._thread = None
        self._cancel = threading.Event()
        self._pause = threading.Event()
        self._lock = threading.Lock()
        self.outage_delay = 60.0
        saved = self.store.get_setting(SETTING, None)
        if isinstance(saved, dict) and saved.get('state') in ('running', 'cancelling'):
            self._save({**saved, 'state': 'interrupted'})

    def status(self) -> dict:
        saved = self.store.get_setting(SETTING, None)
        return {**IDLE, **saved} if isinstance(saved, dict) else dict(IDLE)

    def _save(self, status: dict) -> None:
        self.store.set_setting(SETTING, {**status, 'updated_at': self.clock()})

    def pending(self) -> list[str]:
        """Verified artist IDs with no stored answer yet, once each, most-played artists first. The artists the approved
        recordings credit are linked first (no request is made), so a pass never waits for a name search to know who they are."""
        from meloshelf.application.artist_lookup import link_recording_artists
        from meloshelf.application.artist_photos import WIKIMEDIA_DISCOVERY_VERSION
        link_recording_artists(self.repo.database, clock=self.clock)
        current = ','.join(sorted(c.name for c in self.photos.extras()))
        with self.repo.database.read() as db:
            # A stored 'no photograph' stays final, unless an optional source has been switched on since it was given.
            known = {r['mb_artist_id'] for r in db.execute('SELECT mb_artist_id, status, reason, fetched_at FROM artist_images')
                     if (r['status'] != 'none' or self.clock() - (r['fetched_at'] or 0) < 30 * 86400)
                     and (r['status'] != 'none' or f'[wikimedia:{WIKIMEDIA_DISCOVERY_VERSION}]' in (r['reason'] or ''))
                     and (r['status'] not in self.photos.NEGATIVE or not current or self.photos._answered_with(r['reason']) == current)}
        ids, seen = [], set()
        for a in self.repo.identity_records():          # one pass over the credits, after a person's rejections and merges
            mb = a.get('mb_artist_id')
            if mb and a.get('link_status') in ('linked', 'accepted') and mb not in known and mb not in seen:
                seen.add(mb)
                ids.append(mb)
        return ids

    def start(self) -> dict:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return {'started': False, 'code': 'photo_batch_running'}
            ids = self.pending()
            self._cancel.clear()
            self._pause.clear()
            self._save({'state': 'running', 'done': 0, 'total': len(ids), 'counts': {}, 'started_at': self.clock()})
            self._thread = threading.Thread(target=self._run, args=(ids,), name='photo-batch', daemon=True)
            self._thread.start()
        return {'started': True, 'total': len(ids)}

    def cancel(self) -> None:
        self._cancel.set()

    def pause(self) -> None:
        self._pause.set()

    def wait(self, timeout=None) -> bool:
        if self._thread:
            self._thread.join(timeout)
            return not self._thread.is_alive()
        return True

    def _run(self, ids: list[str]) -> None:
        # Existing tagged artists may have never passed through acoustic recognition. Resolve a bounded set
        # off the request thread, then fetch photos only for names with an unambiguous strong link.
        client = None if self.identity_busy() else (self.identity_client() if callable(self.identity_client) else self.identity_client)
        if client is not None and not self._cancel.is_set():
            try:
                from meloshelf.application.artist_lookup import ArtistLookup
                ArtistLookup(self.repo.database, client).run(limit=200)
                ids = self.pending()
            except Exception:
                log.warning('photo pass: artist identity lookup failed', exc_info=True)
        counts: dict = {}
        started = self.status().get('started_at')
        failures = done = outages = 0
        state = 'done'
        verified = set(ids)          # decided once for the whole pass; ensure() need not recompute it per artist
        pending = deque(ids)
        attempts: dict[str, int] = {}
        exhausted = 0
        while pending:
            mb = pending.popleft()
            if self._cancel.is_set():
                state = 'cancelled'
                break
            if self._pause.is_set():
                state = 'paused'
                break
            try:
                answer = self.photos.ensure(mb, verified_ids=verified)
                result = answer['status']
            except Exception:
                log.warning('photo pass: artist %s failed unexpectedly', mb, exc_info=True)
                result = 'failed'
                answer = {'status': result}
            counts[result] = counts.get(result, 0) + 1
            if result == 'failed':
                attempts[mb] = attempts.get(mb, 0) + 1
                if attempts[mb] < MAX_ARTIST_ATTEMPTS:
                    pending.append(mb)
                else:
                    exhausted += 1
                    done += 1
                failures += 1
            else:
                done += 1
                failures = 0
                outages = 0
            self._save({'state': 'cancelling' if self._cancel.is_set() else 'running', 'done': done, 'total': len(ids),
                        'counts': counts, 'started_at': started})
            if result == 'no_contact':
                state = 'needs_contact'
                break
            if failures >= CONSECUTIVE_FAILURES:
                outages += 1
                if outages >= MAX_OUTAGE_WINDOWS:
                    state = 'provider_unavailable'
                    break
                delay = max(self.outage_delay, float(answer.get('retry_after') or 0))
                self._save({'state': 'running', 'done': done, 'total': len(ids), 'counts': counts,
                            'started_at': started, 'retry_at': self.clock() + delay})
                if self._cancel.wait(delay):
                    state = 'cancelled'
                    break
                failures = 0
        if state == 'done' and exhausted:
            state = 'provider_unavailable'
        self._save({'state': state, 'done': done, 'total': len(ids), 'counts': counts, 'started_at': started})
