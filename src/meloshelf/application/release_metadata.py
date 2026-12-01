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
import json
import time
from collections import defaultdict

from meloshelf.domain.artwork import verified_release
from meloshelf.domain.provider_facts import (ACOUSTIC, CURRENT, HUMAN, SUGGESTED, VERIFIED, Fact, chosen_candidate,
                                             settle)
from meloshelf.domain.release_metadata import parse_release, positions_of, version_mismatch
from meloshelf.domain.artists import canonical_key
from meloshelf.infrastructure.fact_store import FactStore
from meloshelf.infrastructure.match_store import NOT_FOUND, MatchStore
from meloshelf.infrastructure.music_api import APIError, OperationCancelled

APPROVED = ('AUTO_APPROVED', 'USER_APPROVED')
RELEASE_CACHE = 'musicbrainz-release:v1:'
RELEASE_URL = 'https://musicbrainz.org/release/'
RECORDING_URL = 'https://musicbrainz.org/recording/'
STOPPING_KINDS = ('rate_limited', 'provider_error', 'dns', 'tls', 'timeout', 'connection', 'invalid_key')
# The file's own tag each field is compared with: a non-empty, different tag value makes the fact a conflict.
TAG_OF = {'title': 'title', 'artist': 'artist', 'album': 'album', 'year': 'year', 'tracknumber': 'track_no',
          'discnumber': 'disc_no'}


class ReleaseMetadata:
    def __init__(self, database, client, *, clock=time.time, should_cancel=None, offline=False):
        self.database = database
        self.client = client
        self.clock = clock
        self.should_cancel = should_cancel or (lambda: False)
        self.offline = offline
        self.cache = MatchStore(database)
        self.facts = FactStore(database)

    # ── reading the library ────────────────────────────────────────────────────

    def _approved(self) -> list[dict]:
        with self.database.read() as db:
            rows = db.execute(f"""SELECT t.path, t.title, t.artist, t.album, t.year, t.track_no, t.disc_no,
                                         m.data, m.selected_recording_id
                                  FROM match_results m JOIN tracks t ON t.path = m.path
                                  WHERE m.recording_status IN ({','.join('?' * len(APPROVED))})""", APPROVED).fetchall()
        out = []
        for row in rows:
            candidate = chosen_candidate(json.loads(row['data']).get('candidates'), row['selected_recording_id'] or '')
            if candidate and candidate.get('recording_id'):
                out.append({**dict(row), 'candidate': candidate})
        return out

    def _manual(self) -> dict:
        with self.database.read() as db:
            return {r['path']: dict(r) for r in db.execute('SELECT * FROM manual_identities')}

    # ── the run ────────────────────────────────────────────────────────────────

    def run(self) -> dict:
        summary = {'tracks': 0, 'releases_planned': 0, 'requests': 0, 'cache_hits': 0, 'not_found': 0, 'failed': 0,
                   'stopped': '', 'cancelled': False, 'offline_skipped': 0, 'tracks_enriched': 0, 'uncertain_albums': 0}
        tracks = self._approved()
        summary['tracks'] = len(tracks)
        manual = self._manual()
        now = self.clock()
        human = [Fact('track', path, f, m[f], provider='human', level=HUMAN, status=CURRENT,
                      evidence={'source': 'manual identity'}, retrieved_at=float(m['created_at']))
                 for path, m in manual.items() for f in ('title', 'artist', 'album') if m.get(f)]
        summary['facts_removed'] = self.facts.drop_missing_tracks()
        stored = self.facts.facts_for('track', [t['path'] for t in tracks])
        if human:
            self._write(human, {path: stored.get(path, []) for path in manual})
            stored = self.facts.facts_for('track', [t['path'] for t in tracks])
        summary['facts_written'] = 0
        summary['facts_written'] += self._write([f for t in tracks for f in self._recording_facts(t, stored[t['path']], now)],
                                                stored)

        albums = defaultdict(list)
        for t in tracks:
            albums[(t['album'], t['artist'])].append(t)
        to_fetch = defaultdict(list)                    # release id -> tracks of albums verified on it
        for (album, _artist), members in albums.items():
            state = verified_release(album, [m['candidate'].get('release_details') or [] for m in members])
            if state['state'] == 'verified':
                to_fetch[state['release_id']].extend(members)
            elif state['state'] in ('verified_group', 'ambiguous'):
                summary['uncertain_albums'] += 1
                summary['facts_written'] += self._write(
                    [f for m in members for f in self._edition_facts(m, state, stored[m['path']], now)],
                    {m['path']: stored[m['path']] for m in members})
        summary['releases_planned'] = len(to_fetch)

        for release_id in sorted(to_fetch):
            if self.should_cancel():
                summary['cancelled'] = True
                break
            try:
                payload = self._release(release_id, summary)
            except OperationCancelled:
                summary['cancelled'] = True
                break
            except APIError as exc:
                summary['failed'] += 1
                if exc.retryable or exc.kind in STOPPING_KINDS:
                    summary['stopped'] = exc.kind or 'provider_error'
                    break
                continue
            if payload is None:
                continue
            release = parse_release(payload)
            written = self._release_entity_facts(release, now)
            for member in to_fetch[release_id]:
                written += self._release_facts(member, release, stored[member['path']], manual.get(member['path']), now)
            summary['facts_written'] += self._write(written, {m['path']: stored[m['path']] for m in to_fetch[release_id]},
                                                    {release['id']: self.facts.facts('release', release['id'])})
            summary['tracks_enriched'] += len(to_fetch[release_id])
        return summary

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
        if changed:
            self.facts.put_many(changed)
        return len(changed)

    def _release(self, release_id: str, summary: dict):
        """The release payload, or None (not found, or offline with nothing cached). Raises APIError for a failure that
        stores nothing (busy, unreachable, malformed)."""
        key = RELEASE_CACHE + release_id
        cached = self.cache.get_fresh(key)
        if cached is None and self.offline:
            cached = self.cache.get_cache(key)
            if cached is None:
                summary['offline_skipped'] += 1
                return None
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
