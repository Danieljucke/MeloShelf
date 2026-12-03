"""Release and track metadata for acoustically approved recordings, stored as facts with field-level provenance.

What it does, for every approved recording (the candidate a person chose, else the automatic top one):
* recording facts (level ACOUSTIC): the recording ID and the credited artists' IDs. No request is made for these.
* album facts: the approved recordings of an album (same tag album and artist) are checked with
  domain.artwork.verified_release. Only a single agreed release is looked up (``lookup_release``, once per release, cached);
  its tracklist gives each track its position, disc and ISRC, plus album, album artist and date (level VERIFIED); what
  is true of the release itself (group, type, status, original year, disc count, album-artist IDs) is stored once on a
  'release' entity.
  Several editions in one release group give the group but mark the edition 'uncertain'; no position is guessed.
* each value is settled against a person's input (manual identity, level HUMAN), stored facts and the file's own tags:
  a disagreement is stored as a conflict and the other value stays. A version mismatch (live, remix, remaster...), a
  recording listed twice, or an album a person named differently makes the release values suggestions only.

Text-only suggestions (name check) and unapproved results are never used. No music file is opened or written. A failed
request stores nothing and stops the run when the provider is busy; a finished release is cached, so a stopped or
interrupted run resumes without asking again. Offline, only cached releases are used.
"""
import hashlib
import json
import time

from meloshelf.domain.artwork import verified_release
from meloshelf.domain.provider_facts import (ACOUSTIC, CURRENT, HUMAN, SUGGESTED, VERIFIED, Fact, chosen_candidate,
                                             settle)
from meloshelf.domain.release_metadata import parse_release, positions_of, version_mismatch
from meloshelf.domain.artists import canonical_key
from meloshelf.infrastructure.fact_store import FactStore
from meloshelf.infrastructure.match_store import NOT_FOUND, MatchStore, ttl_for
from meloshelf.infrastructure.music_api import APIError, OperationCancelled

APPROVED = ('AUTO_APPROVED', 'USER_APPROVED')
RELEASE_CACHE = 'musicbrainz-release:v1:'
RELEASE_URL = 'https://musicbrainz.org/release/'
RECORDING_URL = 'https://musicbrainz.org/recording/'
FLUSH_FACTS = 4000          # facts committed together; an interrupted run loses at most the albums of the last batch, which it redoes
SIG_FIELD, SIG_PROVIDER = 'signature', 'meloshelf'
SCHEME = 'settle-v1'        # bump when the way facts are made changes: every album is then settled once more
STOPPING_KINDS = ('rate_limited', 'provider_error', 'dns', 'tls', 'timeout', 'connection', 'invalid_key')
# The file's own tag each field is compared with: a non-empty, different tag value makes the fact a conflict.
TAG_OF = {'title': 'title', 'artist': 'artist', 'album': 'album', 'year': 'year', 'tracknumber': 'track_no',
          'discnumber': 'disc_no'}


class ReleaseMetadata:
    def __init__(self, database, client, *, clock=time.time, should_cancel=None, offline=False, max_requests=None):
        self.database = database
        self.client = client
        self.clock = clock
        self.should_cancel = should_cancel or (lambda: False)
        self.offline = offline
        self.max_requests = max_requests          # at most this many MusicBrainz requests in one run; the rest waits for the next
        self.cache = MatchStore(database)
        self.facts = FactStore(database)
        self._pending: list = []
        self._reader = None
        self._stale_used = False

    # ── reading the library ────────────────────────────────────────────────────

    def _groups(self):
        """((album, artist), [rows]) for the approved recordings, one album at a time, so memory follows the largest album and
        never the library. Rows carry the stored match result as raw text: it is parsed only for an album that changed."""
        with self.database.read() as db:
            cursor = db.execute(f"""SELECT t.path, t.title, t.artist, t.album, t.year, t.track_no, t.disc_no,
                                           m.data, m.selected_recording_id, m.recording_status
                                    FROM match_results m JOIN tracks t ON t.path = m.path
                                    WHERE m.recording_status IN ({','.join('?' * len(APPROVED))})
                                      AND m.file_size=t.size AND m.file_mtime_ns=t.mtime_ns
                                      AND (NOT EXISTS (SELECT 1 FROM file_instances fi
                                                       WHERE fi.path=t.path AND fi.state='present')
                                           OR EXISTS (SELECT 1 FROM file_instances fi
                                                      WHERE fi.path=t.path AND fi.state='present'
                                                        AND fi.instance_id=m.instance_id))
                                    ORDER BY t.album, t.artist, t.path""", APPROVED)
            current, rows = None, []
            for row in cursor:
                key = (row['album'], row['artist'])
                if key != current and rows:
                    yield current, rows
                    rows = []
                current = key
                rows.append(row)
            if rows:
                yield current, rows

    @staticmethod
    def _tracks(rows) -> list[dict]:
        out = []
        for row in rows:
            candidate = chosen_candidate(json.loads(row['data']).get('candidates'), row['selected_recording_id'] or '')
            if candidate and candidate.get('recording_id'):
                out.append({**{k: row[k] for k in row.keys() if k != 'data'}, 'candidate': candidate})
        return out

    def _manual(self) -> dict:
        with self.database.read() as db:
            return {r['path']: dict(r) for r in db.execute('''SELECT m.* FROM manual_identities m
                JOIN tracks t ON t.path=m.path AND t.size=m.size AND t.mtime_ns=m.mtime_ns
                LEFT JOIN file_instances fi ON fi.path=m.path AND fi.state='present'
                WHERE (fi.instance_id=m.instance_id OR fi.instance_id IS NULL)''')}

    # ── what is already settled ────────────────────────────────────────────────

    @staticmethod
    def group_key(album: str, artist: str) -> str:
        return 'album:' + hashlib.sha1(json.dumps([album, artist], ensure_ascii=False).encode('utf-8')).hexdigest()

    @staticmethod
    def _input_digest(rows, manual) -> str:
        """Everything an album's facts are made from, as one digest: each file's tags, its stored match result (hashed as the raw
        text, not parsed), the choice a person made and any identity a person typed in. Any change to one file changes the
        digest of its album only."""
        h = hashlib.blake2b(digest_size=16)
        h.update(SCHEME.encode())
        for row in rows:
            m = manual.get(row['path'])
            h.update(repr((row['path'], row['title'], row['artist'], row['album'], row['year'], row['track_no'], row['disc_no'],
                           row['selected_recording_id'], row['recording_status'],
                           (m['title'], m['artist'], m['album'], m['created_at']) if m else None)).encode('utf-8'))
            h.update(row['data'].encode('utf-8'))
        return h.hexdigest()

    def _stored_signatures(self) -> dict:
        with self.database.read() as db:
            rows = db.execute("""SELECT entity_key, value FROM metadata_facts
                                 WHERE entity_kind='release' AND field=? AND provider=?""", (SIG_FIELD, SIG_PROVIDER)).fetchall()
        out = {}
        for r in rows:
            try:
                out[r['entity_key']] = json.loads(r['value'])
            except ValueError:
                pass                                          # an unreadable signature just means "process this album again"
        return out

    def _release_states(self, now: float) -> dict:
        """{release id: (created_at, not-found?, still fresh?)} for every cached release answer, in one query."""
        neg_text = json.dumps(NOT_FOUND, ensure_ascii=False)
        with self.database.read() as db:
            rows = db.execute("""SELECT cache_key, created_at, data = ? AS neg FROM remote_cache
                                 WHERE cache_key >= ? AND cache_key < ?""",
                              (neg_text, RELEASE_CACHE, RELEASE_CACHE[:-1] + chr(ord(RELEASE_CACHE[-1]) + 1))).fetchall()
        out = {}
        for r in rows:
            life = ttl_for(r['cache_key'], NOT_FOUND if r['neg'] else {'id': 'x'})
            out[r['cache_key'][len(RELEASE_CACHE):]] = (r['created_at'], bool(r['neg']), life is None or now - r['created_at'] <= life)
        return out

    @staticmethod
    def _settled_before(old, digest, states) -> bool:
        if not old or old.get('input') != digest:
            return False
        release = old.get('release') or ''
        return True if not release else list(states.get(release, ())) == old.get('cache')

    def _remember(self, key: str, digest: str, release: str, states: dict, now: float) -> None:
        cache = list(states.get(release, ())) if release else None
        self._queue([Fact('release', key, SIG_FIELD, json.dumps({'input': digest, 'release': release, 'cache': cache}),
                          provider=SIG_PROVIDER, level=VERIFIED, status=CURRENT, retrieved_at=now)])

    # ── the run ────────────────────────────────────────────────────────────────

    def run(self) -> dict:
        """Settle the facts of every approved album that changed since it was last settled. An album whose inputs and release answer
        are unchanged is skipped without reconstructing its facts, so a repeated run costs one pass over the stored results."""
        summary = {'tracks': 0, 'releases_planned': 0, 'requests': 0, 'cache_hits': 0, 'not_found': 0, 'failed': 0,
                   'stopped': '', 'cancelled': False, 'offline_skipped': 0, 'tracks_enriched': 0, 'uncertain_albums': 0,
                   'albums_unchanged': 0, 'albums_processed': 0}
        now = self.clock()
        manual = self._manual()
        summary['facts_removed'] = self.facts.drop_missing_tracks()
        summary['facts_stale'] = self.facts.mark_stale_tracks()
        summary['human_facts_stale'] = self.facts.mark_stale_human_facts()
        summary['facts_written'] = self._write_human(manual, now)
        self._flush()
        signatures = self._stored_signatures()
        states = self._release_states(now)
        seen = set()
        with self.database.read() as reader:
            self._reader = reader                         # one connection for the many small reads of an album
            try:
                self._settle_all(summary, manual, signatures, states, seen, now)
            finally:
                self._reader = None
                self._flush()
        if not summary['cancelled'] and not summary['stopped'] and not summary.get('limited'):
            stale = [k for k in signatures if k not in seen]       # albums that left the library
            if stale:
                self.facts.drop_signatures(stale)
        return summary

    def _settle_all(self, summary, manual, signatures, states, seen, now) -> None:
        for (album, artist), rows in self._groups():
            summary['tracks'] += len(rows)
            key = self.group_key(album, artist)
            seen.add(key)
            digest = self._input_digest(rows, manual)
            if self._settled_before(signatures.get(key), digest, states):
                summary['albums_unchanged'] += 1
                continue
            if self.should_cancel():
                summary['cancelled'] = True
                break
            if self.max_requests is not None and summary['requests'] >= self.max_requests:
                summary['limited'] = True            # the budget of this run is spent: remaining albums are settled by a later run
                break
            try:
                self._settle_album(key, digest, rows, manual, states, summary, now)
            except OperationCancelled:
                summary['cancelled'] = True
                break
            except APIError as exc:
                summary['failed'] += 1
                if exc.retryable or exc.kind in STOPPING_KINDS:
                    summary['stopped'] = exc.kind or 'provider_error'
                    break
                continue
            summary['albums_processed'] += 1
            if len(self._pending) >= FLUSH_FACTS:
                self._flush()

    def _write_human(self, manual: dict, now: float) -> int:
        """A person's typed identity as level-1 facts. Small by nature, so it is settled on every run."""
        human = [Fact('track', path, f, m[f], provider='human', level=HUMAN, status=CURRENT,
                      evidence={'source': 'manual identity'}, retrieved_at=float(m['created_at']))
                 for path, m in manual.items() for f in ('title', 'artist', 'album') if m.get(f)]
        if not human:
            return 0
        return self._write(human, self.facts.facts_for('track', list(manual)))

    def _settle_album(self, key, digest, rows, manual, states, summary, now) -> bool:
        tracks = self._tracks(rows)
        if not tracks:
            return False
        paths = [t['path'] for t in tracks]
        stored = self.facts.facts_for('track', paths, self._reader)
        summary['facts_written'] += self._write([f for t in tracks for f in self._recording_facts(t, stored[t['path']], now)], stored)
        album, artist = rows[0]['album'], rows[0]['artist']
        state = verified_release(album, [t['candidate'].get('release_details') or [] for t in tracks])
        if state['state'] in ('verified_group', 'ambiguous'):
            summary['uncertain_albums'] += 1
            summary['facts_written'] += self._write([f for t in tracks for f in self._edition_facts(t, state, stored[t['path']], now)],
                                                    stored)
            self._remember(key, digest, '', states, now)
            return True
        if state['state'] != 'verified':
            self._remember(key, digest, '', states, now)       # nothing is verified: nothing to fetch until the inputs change
            return True
        release_id = state['release_id']
        summary['releases_planned'] += 1
        self._stale_used = False
        payload = self._release(release_id, summary)
        states[release_id] = self._release_states_for(release_id, now) or states.get(release_id, ())
        if payload is None:
            if not self.offline or self._offline_known_missing(release_id):
                self._remember(key, digest, release_id, states, now)      # a definitive "not found" is settled until it expires
            return True
        release = parse_release(payload)
        written = self._release_entity_facts(release, now)
        for t in tracks:
            written += self._release_facts(t, release, stored[t['path']], manual.get(t['path']), now)
        summary['facts_written'] += self._write(written, stored, {release['id']: self.facts.facts('release', release['id'], self._reader)})
        summary['tracks_enriched'] += len(tracks)
        if not self._stale_used:
            self._remember(key, digest, release_id, states, now)      # an expired answer used offline is asked about again online
        return True

    def _release_states_for(self, release_id: str, now: float):
        with self.database.read() as db:
            r = db.execute("SELECT created_at, data = ? AS neg FROM remote_cache WHERE cache_key=?",
                           (json.dumps(NOT_FOUND, ensure_ascii=False), RELEASE_CACHE + release_id)).fetchone()
        if r is None:
            return None
        life = ttl_for(RELEASE_CACHE + release_id, NOT_FOUND if r['neg'] else {'id': 'x'})
        return (r['created_at'], bool(r['neg']), life is None or now - r['created_at'] <= life)

    def _offline_known_missing(self, release_id: str) -> bool:
        return self.cache.get_cache(RELEASE_CACHE + release_id) == NOT_FOUND

    def _write(self, facts, stored_tracks, stored_releases=None) -> int:
        """Write only facts that differ from what is stored (value, status, level, source or evidence); a repeated run
        over an unchanged library writes nothing."""
        known = {}
        for group in (stored_tracks, stored_releases or {}):
            for existing in group.values():
                for f in existing:
                    known[(f.entity_kind, f.entity_key, f.field, f.provider)] = f
        changed = []
        for f in facts:
            old = known.get((f.entity_kind, f.entity_key, f.field, f.provider))
            if old is None or (old.value, old.status, old.level, old.provider_id, old.evidence) != \
                    (f.value, f.status, f.level, f.provider_id, f.evidence):
                changed.append(f)
        self._queue(changed)
        return len(changed)

    def _queue(self, facts) -> None:
        """Facts wait here and are committed together (see FLUSH_FACTS): a disk flush per album was most of the first pass."""
        self._pending.extend(facts)

    def _flush(self) -> None:
        if self._pending:
            pending, self._pending = self._pending, []
            self.facts.put_many(pending)

    def _release(self, release_id: str, summary: dict):
        """The release payload, or None (not found, or offline with nothing cached). Raises APIError for a failure that
        stores nothing (busy, unreachable, malformed)."""
        key = RELEASE_CACHE + release_id
        cached = self.cache.get_fresh(key, now=self.clock())
        if cached is None and self.offline:
            cached = self.cache.get_cache(key)
            if cached is None:
                summary['offline_skipped'] += 1
                return None
            self._stale_used = True
        if cached is not None:
            summary['cache_hits'] += 1
            if cached == NOT_FOUND:
                summary['not_found'] += 1
                return None
            return cached
        summary['requests'] += 1
        try:
            payload = self.client.lookup_release(release_id)
        except APIError as exc:
            if exc.status == 404:
                self.cache.put_cache(key, NOT_FOUND)       # definitive: asked again only after the short negative life
                summary['not_found'] += 1
                return None
            raise
        release = parse_release(payload)
        if release is None or release['id'] != release_id.lower():
            raise APIError('MusicBrainz sent a release response MeloShelf cannot read.', kind='malformed')
        self.cache.put_cache(key, payload)
        return payload

    # ── facts ──────────────────────────────────────────────────────────────────

    @staticmethod
    def _settled(facts, existing, track) -> list[Fact]:
        out = []
        for f in facts:
            tag = track.get(TAG_OF.get(f.field, ''), '') if f.field in TAG_OF else ''
            out.append(settle(f, existing, tag_value='' if tag is None else str(tag)))
        return out

    def _recording_facts(self, track, existing, now) -> list[Fact]:
        """The identities of an approved recording. Its title, credit and length already live in the stored result, with
        their evidence; they are not copied here."""
        c = track['candidate']
        rid = c['recording_id']
        base = dict(provider='musicbrainz', provider_id=rid, level=ACOUSTIC, source_url=RECORDING_URL + rid, retrieved_at=now)
        facts = [Fact('track', track['path'], 'recording_id', rid, **base)]
        ids = [a['mb_artist_id'] for a in c.get('artist_credits') or [] if a.get('mb_artist_id')]
        if ids:
            facts.append(Fact('track', track['path'], 'artist_ids', json.dumps(ids), **base))
        return self._settled(facts, existing, track)

    @staticmethod
    def _release_entity_facts(release, now) -> list[Fact]:
        """What is true of the release itself, stored once for it rather than on each of its tracks."""
        def fact(name, value):
            return Fact('release', release['id'], name, str(value), provider='musicbrainz', provider_id=release['id'],
                        level=VERIFIED, status=CURRENT, source_url=RELEASE_URL + release['id'], retrieved_at=now)
        facts = [fact('disctotal', release['disc_total'])]
        for name, value in (('title', release['title']), ('release_group_id', release['group_id']),
                            ('original_year', release['original_year']), ('release_type', release['primary_type']),
                            ('release_status', release['status'])):
            if value:
                facts.append(fact(name, value))
        ids = [a['mb_artist_id'] for a in release['artist_credits'] if a['mb_artist_id']]
        if ids:
            facts.append(fact('albumartist_ids', json.dumps(ids)))
        if release['secondary_types']:
            facts.append(fact('release_secondary_types', json.dumps(release['secondary_types'])))
        return facts

    def _edition_facts(self, track, state, existing, now) -> list[Fact]:
        base = dict(provider='musicbrainz', level=VERIFIED, retrieved_at=now)
        facts = [Fact('track', track['path'], 'edition', 'uncertain', status=SUGGESTED,
                      evidence={'reason': state['reason'], 'release_ids': list(state['release_ids'])}, **base)]
        if state['state'] == 'verified_group':
            facts.append(Fact('track', track['path'], 'release_group_id', state['group_id'], provider_id=state['group_id'],
                              source_url='https://musicbrainz.org/release-group/' + state['group_id'],
                              evidence={'reason': state['reason']}, **base))
        return self._settled(facts, existing, track)

    def _release_facts(self, track, release, existing, manual, now) -> list[Fact]:
        rid = track['candidate']['recording_id']
        positions = positions_of(release, rid)
        doubt = ''
        if not positions:
            doubt = 'the release does not list this recording'
        elif len(positions) > 1:
            doubt = f'the recording is listed {len(positions)} times on this release'
        mismatch = version_mismatch(track['title'] or '', track['album'] or '', release, positions[0] if positions else None)
        if mismatch:
            doubt = f'version mismatch: {mismatch}'
        if manual and manual.get('album') and canonical_key(manual['album']) != canonical_key(release['title']):
            doubt = 'a person named a different album for this file'
        status = SUGGESTED if doubt else CURRENT
        evidence = {'reason': doubt} if doubt else {}

        def fact(field_name, value):
            return Fact('track', track['path'], field_name, str(value), provider='musicbrainz', provider_id=release['id'],
                        level=VERIFIED, status=status, evidence=evidence,
                        source_url=RELEASE_URL + release['id'], retrieved_at=now)

        # The release's own facts (group, type, totals, IDs) are stored once on the release; a track keeps what is compared
        # with its own tags or differs between its tracks.
        facts = [fact('release_id', release['id']), fact('album', release['title'])]
        for name, value in (('albumartist', release['artist']), ('date', release['date']), ('year', release['year'])):
            if value:
                facts.append(fact(name, value))
        if positions:
            p = positions[0]
            facts += [fact('tracknumber', p['track']), fact('tracktotal', p['track_total']), fact('discnumber', p['disc'])]
            if len(p['isrcs']) == 1:
                facts.append(fact('isrc', p['isrcs'][0]))
            elif p['isrcs']:
                facts.append(Fact('track', track['path'], 'isrc', p['isrcs'][0], provider='musicbrainz',
                                  provider_id=release['id'], level=VERIFIED, status=SUGGESTED,
                                  evidence={'all_isrcs': p['isrcs'], 'reason': 'several ISRCs for this recording'},
                                  source_url=RELEASE_URL + release['id'], retrieved_at=now))
        return self._settled(facts, existing, track)
