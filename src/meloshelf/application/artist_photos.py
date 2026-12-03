"""Artist photographs: licensed, attributed, verified identities only, cached within a bound, correctable by a person.

ensure(mb_id)   fetch and cache a photograph, but only for a verified artist ID: a strong provider link or a person's
                accept, after a person's rejections. Suggested, ambiguous, rejected and unlinked identities get nothing (the page
                shows initials). A person's own photograph (or their choice of none) is never replaced by a provider's.
reject_image / reconsider_image   "not this photograph": the exact image (its address and its bytes) is never applied again for
                this artist, other images stay eligible; an append-only log, reopened only by an explicit reconsider.
image(mb_id)    the image that applies now: a person's choice if one stands, otherwise the cached provider photograph.
info(mb_id)     attribution (author, licence, source page) and provenance for the image that applies.
set_manual / clear_manual / undo   a person's append-only choices; nothing is written into any music file.

A missing photograph or a refused licence is remembered; a provider failure is not, so a later attempt can succeed.
"""
import hashlib
import logging
import time
from pathlib import Path

from meloshelf.domain.artist_identity import active_decisions
from meloshelf.domain.artwork import EXTENSION, IMAGE_TYPES, UUID, license_acceptable, sniff_image
from meloshelf.domain.artwork_rights import Rights, rights_for, usage_state
from meloshelf.infrastructure.art_sources import SourceError
from meloshelf.infrastructure.atomic_file import write_atomic
from meloshelf.infrastructure.music_api import APIError

log = logging.getLogger(__name__)

MAX_IMAGE_BYTES = 1_000_000
MAX_TOTAL_BYTES = 100_000_000
MISSING_RETRY_SECONDS = 30 * 86400
WIKIMEDIA_DISCOVERY_VERSION = 'pageimage-v1'


class PhotoError(ValueError):
    """A request was refused; the message is safe to show to the user."""


class ArtistPhotoService:
    def __init__(self, database, directory, provider, *, max_total_bytes=MAX_TOTAL_BYTES,
                 max_image_bytes=MAX_IMAGE_BYTES, clock=time.time, extras=None):
        self.database = database
        self._extras = extras                         # optional fallback providers (Fanart.tv, TheAudioDB), never the first choice
        self.directory = Path(directory)
        self._provider = provider
        self.max_total_bytes = max_total_bytes
        self.max_image_bytes = max_image_bytes
        self.clock = clock

    def provider(self):
        return self._provider() if callable(self._provider) else self._provider

    # ── verification ─────────────────────────────────────────────────────────────

    def _revision(self) -> tuple:
        """A cheap fingerprint of everything that decides who an artist is, so the verified set is recomputed only after a
        scan, a lookup, a merge or a person's decision changed something."""
        with self.database.read() as db:
            return (tuple(db.execute('SELECT COUNT(*), COALESCE(MAX(looked_up_at),0) FROM artist_links').fetchone()),
                    tuple(db.execute('SELECT COUNT(*), COALESCE(MAX(id),0) FROM artist_link_decisions').fetchone()),
                    tuple(db.execute('SELECT COUNT(*), COALESCE(MAX(id),0) FROM artist_corrections').fetchone()),
                    tuple(db.execute('SELECT COUNT(*), COALESCE(SUM(LENGTH(artist)+LENGTH(album)),0), COALESCE(MAX(mtime_ns),0) '
                                     'FROM tracks').fetchone()))

    def verified_ids(self) -> set:
        """Every artist ID that currently identifies an artist of the library, as the Artists view decides it: a strong provider
        link or a person's accept, after the person's rejections and merges."""
        revision = self._revision()
        cached = getattr(self, '_verified_cache', None)
        if cached is None or cached[0] != revision:
            from meloshelf.infrastructure.repository import LibraryRepository
            cached = (revision, LibraryRepository(self.database).verified_artist_ids())
            self._verified_cache = cached
        return cached[1]

    def verified(self, mb_id: str, *, verified_ids=None) -> bool:
        """A strong provider link, or a person's standing accept, names this artist ID, and no rejection of the person's
        takes it away. An accept that a later reject followed is not verified."""
        return mb_id in (verified_ids if verified_ids is not None else self.verified_ids())

    # ── fetching ─────────────────────────────────────────────────────────────────

    NEGATIVE = ('none', 'rejected_license', 'rejected_image')

    def extras(self) -> list:
        return list((self._extras() if callable(self._extras) else self._extras) or [])

    def _sources_marker(self) -> str:
        names = sorted(c.name for c in self.extras())
        return f' [wikimedia:{WIKIMEDIA_DISCOVERY_VERSION}]' + (f' [sources:{",".join(names)}]' if names else '')

    def _answered_with(self, reason: str) -> str:
        """The optional sources a stored negative answer was given with ('' for the original Commons-only answer)."""
        import re
        found = re.search(r'\[sources:([^\]]*)\]', reason or '')
        return found.group(1) if found else ''

    HUMAN_REJECTION = 'rejected by you'

    def ensure(self, mb_id: str, *, verified_ids=None) -> dict:
        if not isinstance(mb_id, str) or not UUID.match(mb_id):
            raise PhotoError('That is not a MusicBrainz artist ID.')
        mb_id = mb_id.lower()
        standing = self._standing(mb_id)
        if standing is not None:           # a person's own photograph, or their choice of none, is never replaced automatically
            return {'status': 'cleared' if standing['action'] == 'clear' else 'manual'}
        if not self.verified(mb_id, verified_ids=verified_ids):
            return {'status': 'unverified', 'reason': 'This artist identity is not verified, so no photograph is fetched.'}
        with self.database.read() as db:
            existing = db.execute('SELECT status, reason, fetched_at FROM artist_images WHERE mb_artist_id=?', (mb_id,)).fetchone()
        if existing:
            # Retry a missing image after a month or when a new optional source becomes available.
            current = ','.join(sorted(c.name for c in self.extras()))
            expired_missing = (existing['status'] == 'none' and
                               self.clock() - (existing['fetched_at'] or 0) >= MISSING_RETRY_SECONDS)
            stale_discovery = (existing['status'] == 'none' and
                               f'[wikimedia:{WIKIMEDIA_DISCOVERY_VERSION}]' not in (existing['reason'] or ''))
            if not expired_missing and not stale_discovery and not (existing['status'] in self.NEGATIVE and current and self._answered_with(existing['reason']) != current):
                return {'status': existing['status']}
        provider = self.provider()
        if provider is None and not self.extras():
            return {'status': 'no_contact', 'reason': 'Save a MusicBrainz contact in Settings to fetch photographs.'}
        rejected_shas, rejected_locators = self._rejected(mb_id)
        skipped = False
        wiki = {'status': 'none', 'reason': ''}
        wiki_failure = None
        wiki_download_failure = None
        if provider is not None:
            try:
                wiki = provider.find(mb_id)
            except APIError as exc:
                wiki_failure = exc
        if wiki.get('status') == 'found' and license_acceptable(wiki.get('license', '')):
            if 'wikimedia:' + wiki.get('file', '') in rejected_locators:
                skipped = True             # the exact file was rejected: it is not downloaded again
            else:
                outcome = self._fetch_wikimedia(mb_id, provider, wiki, rejected_shas)
                if outcome is not None:
                    if outcome['status'] != 'failed':
                        return outcome
                    wiki_download_failure = outcome
                else:
                    skipped = True
        outcome = self._try_extras(mb_id, rejected_shas, rejected_locators)
        if isinstance(outcome, dict):
            return outcome
        if wiki_download_failure is not None:
            return wiki_download_failure
        if wiki_failure is not None:
            return {'status': 'failed', 'reason': str(wiki_failure), 'provider': 'wikimedia',
                    'kind': wiki_failure.kind, 'http_status': wiki_failure.status,
                    'retry_after': wiki_failure.retry_after, 'retryable': wiki_failure.retryable}
        skipped = skipped or bool(outcome)
        marker = self._sources_marker()
        if skipped:
            self._record(mb_id, 'rejected_image', reason=self.HUMAN_REJECTION + marker)
            return {'status': 'rejected_image'}
        if wiki.get('status') == 'found':
            self._record(mb_id, 'rejected_license', license=wiki.get('license', ''), author=wiki.get('author', ''),
                         source_url=wiki.get('source_url', ''), reason='the licence does not allow reuse' + marker)
            return {'status': 'rejected_license'}
        self._record(mb_id, 'none', reason=(wiki.get('reason', '') or '') + marker)
        return {'status': 'none'}

    def _try_extras(self, mb_id: str, rejected_shas=frozenset(), rejected_locators=frozenset()):
        """Optional providers, in order. A rate limit or outage stops the attempt without storing anything; an answer that cannot
        be trusted (wrong host, not an image) is skipped, and so is an image the person rejected (by address before any download,
        by bytes after). Returns a result dict, or True when something was skipped because of a rejection, else False."""
        skipped = False
        for client in self.extras():
            try:
                found = client.artist_thumb(mb_id)
                if not found:
                    continue
                if f"{client.name}:{found['url']}" in rejected_locators:
                    skipped = True
                    continue
                declared, data = client.download(found['url'])
            except APIError as exc:
                return {'status': 'failed', 'reason': str(exc)}
            except SourceError:
                continue
            real = sniff_image(data)
            if real is None or len(data) > self.max_image_bytes:
                continue
            if hashlib.sha256(data).hexdigest() in rejected_shas:
                skipped = True
                continue
            self._record(mb_id, 'available', provenance=client.name, file_key=self._store(data, real), content_type=real, size=len(data),
                         license=found.get('license', ''), author=found.get('author', ''), source_url=found.get('source_url', ''),
                         source_file=found.get('url', ''))
            self._evict()
            return {'status': 'available', 'provenance': client.name}
        return skipped

    def _fetch_wikimedia(self, mb_id: str, provider, found: dict, rejected_shas=frozenset()):
        """The stored result, or None when the image is one the person rejected."""
        try:
            declared, data = provider.download(found['thumb_url'])
        except APIError as exc:
            return {'status': 'failed', 'reason': str(exc)}
        real = sniff_image(data)
        if real is None or real != declared or len(data) > self.max_image_bytes:
            self._record(mb_id, 'rejected_image', reason='not a JPEG or PNG within the size limit',
                         source_url=found.get('source_url', ''))
            return {'status': 'rejected_image'}
        if hashlib.sha256(data).hexdigest() in rejected_shas:
            return None
        file_key = self._store(data, real)
        self._record(mb_id, 'available', file_key=file_key, content_type=real, size=len(data),
                     license=found.get('license', ''), author=found.get('author', ''),
                     source_url=found.get('source_url', ''), source_file=found.get('file', ''))
        self._evict()
        return {'status': 'available'}

    def _store(self, data: bytes, content_type: str) -> str:
        """Content-addressed and atomic: identical bytes are stored once, and a crash never leaves a half-written image."""
        key = hashlib.sha256(data).hexdigest() + '.' + EXTENSION[content_type]
        path = self.directory / key
        if not path.exists():
            write_atomic(path, data)
        return key

    def _record(self, mb_id, status, **fields):
        with self.database.write() as db:
            db.execute('''INSERT OR REPLACE INTO artist_images(mb_artist_id,status,provenance,file_key,content_type,size,
                          license,author,source_url,source_file,reason,fetched_at)
                          VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',
                       (mb_id, status, fields.get('provenance', 'wikimedia'), fields.get('file_key', ''), fields.get('content_type', ''), fields.get('size', 0),
                        fields.get('license', ''), fields.get('author', ''), fields.get('source_url', ''),
                        fields.get('source_file', ''), fields.get('reason', ''), self.clock()))

    # ── "not this photograph" ────────────────────────────────────────────────────

    def rejections(self, mb_id: str) -> list[dict]:
        """The whole append-only rejection history of one artist, oldest first."""
        with self.database.read() as db:
            rows = db.execute("SELECT * FROM artwork_rejections WHERE kind='artist' AND key=? ORDER BY id", (mb_id.lower(),)).fetchall()
        return [dict(r) for r in rows]

    def _rejected(self, mb_id: str) -> tuple[frozenset, frozenset]:
        """(hashes, addresses) of the images this person's standing rejections name."""
        rows = self.rejections(mb_id)
        reopened = {r['ref'] for r in rows if r['action'] == 'reconsider'}
        standing = [r for r in rows if r['action'] == 'reject' and r['id'] not in reopened]
        return (frozenset(r['image_sha256'] for r in standing if r['image_sha256']),
                frozenset(r['locator'] for r in standing if r['locator']))

    def reject_image(self, mb_id: str, note: str = '') -> int:
        """The person says the provider photograph now stored is not this artist (or not wanted). The image is remembered by its
        address and its bytes, removed from display, and never applied again for this artist until a reconsider. Other images
        of the artist stay eligible. Returns the event id."""
        if not isinstance(mb_id, str) or not UUID.match(mb_id):
            raise PhotoError('That is not a MusicBrainz artist ID.')
        mb_id = mb_id.lower()
        row = self._provider_row(mb_id)
        if row is None:
            raise PhotoError('There is no provider photograph to reject. To show no photograph at all, clear it instead.')
        digest = row['file_key'].split('.')[0]
        locator = f"{row['provenance']}:{row['source_file']}" if row['source_file'] else ''
        with self.database.write() as db:
            cursor = db.execute('''INSERT INTO artwork_rejections(kind,key,action,image_sha256,locator,provider,note,at)
                                   VALUES('artist',?,'reject',?,?,?,?,?)''',
                                (mb_id, digest, locator, row['provenance'], note[:200], self.clock()))
            event = cursor.lastrowid
        self._record(mb_id, 'rejected_image', provenance=row['provenance'], reason=self.HUMAN_REJECTION + self._sources_marker(),
                     source_url=row['source_url'])
        with self.database.read() as db:
            shared = db.execute('SELECT 1 FROM artist_images WHERE file_key=? LIMIT 1', (row['file_key'],)).fetchone()
        if not shared:
            try:
                (self.directory / row['file_key']).unlink()
            except OSError:
                pass
        return event

    def reconsider_image(self, event_id: int) -> int:
        """Reopen a rejection: that image may be applied again by the next automatic pass. The rejection stays in the history."""
        with self.database.write() as db:
            target = db.execute("SELECT * FROM artwork_rejections WHERE id=? AND kind='artist' AND action='reject'", (event_id,)).fetchone()
            if target is None:
                raise PhotoError('That rejection does not exist.')
            if db.execute("SELECT 1 FROM artwork_rejections WHERE action='reconsider' AND ref=?", (event_id,)).fetchone():
                raise PhotoError('That rejection has already been reconsidered.')
            cursor = db.execute('''INSERT INTO artwork_rejections(kind,key,action,ref,provider,note,at)
                                   VALUES('artist',?,'reconsider',?,?,?,?)''',
                                (target['key'], event_id, target['provider'], '', self.clock()))
            # The stored "rejected by you" answer would keep the artist closed; remove it so the next pass asks again.
            db.execute("DELETE FROM artist_images WHERE mb_artist_id=? AND status='rejected_image' AND reason LIKE ?",
                       (target['key'], self.HUMAN_REJECTION + '%'))
            return cursor.lastrowid

    def total_bytes(self) -> int:
        with self.database.read() as db:
            return db.execute("SELECT COALESCE(SUM(size),0) FROM artist_images WHERE status='available'").fetchone()[0]

    def _evict(self):
        """Keep the provider cache within its bound by removing the oldest images first."""
        while self.total_bytes() > self.max_total_bytes:
            with self.database.write() as db:
                row = db.execute("""SELECT mb_artist_id, file_key FROM artist_images WHERE status='available'
                                    ORDER BY fetched_at LIMIT 1""").fetchone()
                if row is None:
                    return
                db.execute('DELETE FROM artist_images WHERE mb_artist_id=?', (row['mb_artist_id'],))
                shared = db.execute('SELECT 1 FROM artist_images WHERE file_key=? LIMIT 1', (row['file_key'],)).fetchone()
            if not shared:
                try:
                    (self.directory / row['file_key']).unlink()
                except OSError:
                    pass

    # ── what applies now ─────────────────────────────────────────────────────────

    def decisions(self, key: str | None = None) -> list[dict]:
        with self.database.read() as db:
            if key is None:
                rows = db.execute("SELECT * FROM artwork_decisions WHERE kind='artist' ORDER BY id").fetchall()
            else:
                rows = db.execute("SELECT * FROM artwork_decisions WHERE kind='artist' AND key=? ORDER BY id",
                                  (key,)).fetchall()
        return [dict(r) for r in rows]

    def _standing(self, mb_id: str):
        """The person's latest standing set or clear for this artist, or None."""
        log = self.decisions(mb_id.lower())
        undone = {d['ref'] for d in log if d['action'] == 'undo'}
        standing = [d for d in log if d['action'] in ('set', 'clear') and d['id'] not in undone]
        return standing[-1] if standing else None

    def _provider_row(self, mb_id: str):
        with self.database.read() as db:
            row = db.execute("SELECT * FROM artist_images WHERE mb_artist_id=? AND status='available'",
                             (mb_id.lower(),)).fetchone()
        return dict(row) if row else None

    def image(self, mb_id: str):
        """(content_type, bytes) for the image that applies, or None (the page then shows initials)."""
        standing = self._standing(mb_id)
        if standing is not None:
            if standing['action'] == 'clear':
                return None
            return self._read(standing['file_key'], standing['content_type'])
        row = self._provider_row(mb_id)
        return self._read(row['file_key'], row['content_type']) if row and self.verified(mb_id.lower()) else None

    def _read(self, file_key: str, content_type: str):
        try:
            return content_type, (self.directory / file_key).read_bytes()
        except OSError:
            return None

    def _with_rights(self, info: dict, mb_id: str, retrieved_at: float, *, entity: str = '') -> dict:
        """Provenance every image carries: who supplied it, which entity it was for, when, whether it is confirmed, and what may be
        done with it. A photograph shown for a verified artist is CONFIRMED as to identity; that says nothing about copyright, and a
        photograph is never written into a music file, whatever its provider's terms."""
        base = rights_for(info['provenance'])
        rights = Rights(base.display, False, base.basis)
        return {**info, 'provider_entity': {'artist': mb_id, 'image': entity}, 'retrieved_at': retrieved_at, 'state': 'confirmed',
                'rights': rights.as_dict(),
                'usage': {'display': usage_state('confirmed', rights, 'display'), 'embed': usage_state('confirmed', rights, 'embed')}}

    def _provider_info(self, row: dict) -> dict:
        return self._with_rights({'provenance': row['provenance'], 'license': row['license'], 'author': row['author'],
                                  'source_url': row['source_url'], 'source_file': row['source_file']},
                                 row['mb_artist_id'], row['fetched_at'], entity=row['source_file'])

    def info(self, mb_id: str) -> dict | None:
        standing = self._standing(mb_id)
        if standing is not None:
            if standing['action'] == 'clear':
                return None
            return self._with_rights({'provenance': 'user', 'license': '', 'author': 'chosen by you', 'source_url': '',
                                      'note': standing['note'], 'event_id': standing['id']}, mb_id.lower(), standing['at'])
        row = self._provider_row(mb_id)
        if not row or not self.verified(mb_id.lower()):
            return None
        return self._provider_info(row)

    def summaries(self, mb_ids, *, trusted: bool = False) -> dict:
        """info() for many IDs, for the Artists view: {mb_id: info} only where an image applies. ``trusted`` says the IDs were just
        taken from the canonical artists (which already apply a person's rejections), so they are not verified a second time."""
        keys = sorted({m.lower() for m in mb_ids if m})
        if not keys:
            return {}
        marks = ','.join('?' * len(keys))
        with self.database.read() as db:   # two queries for the whole page; no image bytes are read
            rows = {r['mb_artist_id']: dict(r) for r in db.execute(
                f"SELECT * FROM artist_images WHERE status='available' AND mb_artist_id IN ({marks})", keys)}
            log = [dict(r) for r in db.execute(
                f"SELECT * FROM artwork_decisions WHERE kind='artist' AND key IN ({marks}) ORDER BY id", keys)]
        undone = {d['ref'] for d in log if d['action'] == 'undo'}
        standing = {}
        for d in log:
            if d['action'] in ('set', 'clear') and d['id'] not in undone:
                standing[d['key']] = d
        out = {}
        verified = None
        for mb in keys:
            choice = standing.get(mb)
            if choice is not None:
                if choice['action'] == 'set':
                    out[mb] = self._with_rights({'provenance': 'user', 'license': '', 'author': 'chosen by you', 'source_url': '',
                                                 'note': choice['note'], 'event_id': choice['id']}, mb, choice['at'])
            elif mb in rows:
                if not trusted and verified is None:
                    verified = self.verified_ids()               # computed only when a provider image is actually about to be shown
                if trusted or mb in verified:
                    out[mb] = self._provider_info(rows[mb])
        return out

    def controls(self, mb_id: str) -> dict:
        """What the artist page may offer for this artist's photograph, from the stored state: whether a provider photograph is
        showing, the person's own choice (and the event that undoes it), and the latest rejection still standing (and the event that
        reconsiders it). Identity is not touched here: rejecting a photograph never changes who the artist is."""
        mb_id = mb_id.lower()
        standing = self._standing(mb_id)
        rows = self.rejections(mb_id)
        reopened = {r['ref'] for r in rows if r['action'] == 'reconsider'}
        open_rejections = [r for r in rows if r['action'] == 'reject' and r['id'] not in reopened]
        return {'provider_image': standing is None and self._provider_row(mb_id) is not None,
                'own': ({'event_id': standing['id'], 'cleared': standing['action'] == 'clear'} if standing else None),
                'rejection': ({'event_id': open_rejections[-1]['id'], 'provider': open_rejections[-1]['provider']}
                              if open_rejections else None)}

    # ── a person's choices ───────────────────────────────────────────────────────

    def set_manual(self, mb_id: str, content_type: str, data: bytes, note: str = '') -> int:
        if content_type not in IMAGE_TYPES:
            raise PhotoError('Use a JPEG or PNG image.')
        if sniff_image(data) != content_type:
            raise PhotoError('That file is not a real JPEG or PNG image.')
        if len(data) > self.max_image_bytes:
            raise PhotoError(f'The image is larger than {self.max_image_bytes // 1000} KB.')
        key = self._store(data, content_type)
        return self._decide(mb_id, 'set', file_key=key, content_type=content_type, size=len(data), note=note[:200])

    def clear_manual(self, mb_id: str, note: str = '') -> int:
        return self._decide(mb_id, 'clear', note=note[:200])

    def undo(self, event_id: int) -> int:
        with self.database.write() as db:
            rows = [dict(r) for r in db.execute("SELECT * FROM artwork_decisions WHERE kind='artist' ORDER BY id")]
            target = next((r for r in rows if r['id'] == event_id), None)
            if target is None or target['action'] == 'undo':
                raise PhotoError('That choice cannot be undone.')
            if any(r['action'] == 'undo' and r['ref'] == event_id for r in rows):
                raise PhotoError('That choice has already been undone.')
            cursor = db.execute('''INSERT INTO artwork_decisions(kind,key,action,source,ref,at)
                                   VALUES('artist',?,'undo','user',?,?)''', (target['key'], event_id, self.clock()))
            return cursor.lastrowid

    def _decide(self, mb_id, action, **fields) -> int:
        if not isinstance(mb_id, str) or not UUID.match(mb_id):
            raise PhotoError('That is not a MusicBrainz artist ID.')
        with self.database.write() as db:
            cursor = db.execute('''INSERT INTO artwork_decisions(kind,key,action,source,file_key,content_type,size,note,at)
                                   VALUES('artist',?,?,'user',?,?,?,?,?)''',
                                (mb_id.lower(), action, fields.get('file_key', ''), fields.get('content_type', ''),
                                 fields.get('size', 0), fields.get('note', ''), self.clock()))
            return cursor.lastrowid
