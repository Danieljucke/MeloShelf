"""Looks up each distinct artist name once against MusicBrainz and stores the result.

Only names that have no stored result are sent (unless forced). A provider failure stops the run and stores
nothing for the names that failed; the Artists view keeps working on the heuristic grouping.
"""
import json
import time
from collections import Counter, defaultdict

from meloshelf.domain.artist_identity import AMBIGUOUS, LINKED, ArtistCandidate, LinkDecision, active_decisions, decide_link
from meloshelf.domain.artists import canonical_key
from meloshelf.domain.primary_artist import analyse_credit, known_artists
from meloshelf.infrastructure.artist_identity_store import RECORDING_PROVENANCE, ArtistLinks
from meloshelf.domain.artist_credits import parse_artist_credits
from meloshelf.infrastructure.music_api import APIError


BATCH = 100
APPROVED = ('AUTO_APPROVED', 'USER_APPROVED')
RECORDING_CACHE_PREFIX = 'musicbrainz:v1:'      # the recording lookup recognition already cached


def approved_recording_credits(database):
    """Yield the credited artists of each acoustically approved recording: the candidate a person chose, else the
    automatically approved top candidate. Results stored before credits were kept are read from the cached recording
    lookup; nothing is fetched."""
    with database.read() as db:
        rows = db.execute(f"""SELECT data, selected_recording_id FROM match_results
                              WHERE recording_status IN ({','.join('?' * len(APPROVED))})""", APPROVED).fetchall()
    missing = []
    for row in rows:
        candidates = json.loads(row['data']).get('candidates') or []
        chosen = row['selected_recording_id'] or ''
        top = next((c for c in candidates if chosen and c.get('recording_id') == chosen), None)
        if top is None and not chosen and candidates:
            top = candidates[0]
        if top is None:
            continue
        if 'artist_credits' in top:
            yield list(top['artist_credits'] or [])
        elif top.get('recording_id'):
            missing.append(top['recording_id'])
    for recording_id in missing:
        with database.read() as db:
            cached = db.execute('SELECT data FROM remote_cache WHERE cache_key=?',
                                (RECORDING_CACHE_PREFIX + recording_id,)).fetchone()
        if cached:
            yield list(parse_artist_credits(json.loads(cached['data'])))


def _rejected_ids(database) -> dict:
    """{credit key: artist IDs a person has rejected for it} from the standing decisions."""
    from meloshelf.infrastructure.artist_suggestions import SuggestionDecisions
    out = defaultdict(set)
    for key, decisions in SuggestionDecisions(database).by_key().items():
        for d in active_decisions(decisions):
            if d['action'] == 'reject' and d.get('mb_artist_id'):
                out[key].add(d['mb_artist_id'])
    return out


def link_recording_artists(database, *, clock=time.time) -> dict:
    """Link each credited name to the artist ID its approved recordings credit, without any request.

    One ID across every approved recording links the name. Two or more IDs for one name leave it ambiguous for a person.
    An ID a person rejected for the name is never linked again. Credits without an ID link nothing: names alone are not
    proof. The stored-link rules (ArtistLinks) keep a disagreeing earlier link as a conflict for a person."""
    ids, shown, counts, artist_names = defaultdict(set), {}, Counter(), {}
    for credits in approved_recording_credits(database):
        for entry in credits:
            mb_id, name = entry.get('mb_artist_id') or '', entry.get('name') or ''
            key = canonical_key(name)
            if not mb_id or not key:
                continue
            ids[key].add(mb_id)
            shown.setdefault(key, name)
            counts[key] += 1
            artist_names[mb_id] = entry.get('artist_name') or name
    rejected = _rejected_ids(database)
    stored = ArtistLinks(database).all()
    summary = {'linked': 0, 'ambiguous': 0, 'unchanged': 0, 'rejected_by_person': 0}
    pending = []
    for key in sorted(ids):
        usable = sorted(ids[key] - rejected.get(key, set()))
        if not usable:
            summary['rejected_by_person'] += 1
            continue
        n = counts[key]
        plural = '' if n == 1 else 's'
        # The library calls this artist by the name its tags credit, and that name decides the card, the profile page and the
        # folder (organize_service._folder_names reads it). So the link carries the credited name; the artist's own MusicBrainz
        # name, when it differs ("Social Club" credited, "Social Club Misfits" in the catalogue), is kept as evidence.
        credited = shown[key]
        candidates = tuple({'mb_artist_id': i, 'name': credited, 'score': 100, 'aliases': [],
                            'disambiguation': (f'MusicBrainz name: {artist_names[i]}' if canonical_key(artist_names[i]) != key else '')}
                           for i in usable)
        if len(usable) == 1:
            decision = LinkDecision(LINKED, mb_id=usable[0], name=credited, provenance=RECORDING_PROVENANCE,
                                    reason=f'{n} approved recording{plural} credit this artist ID', candidates=candidates)
        else:
            decision = LinkDecision(AMBIGUOUS, provenance=RECORDING_PROVENANCE, matched=tuple(usable), candidates=candidates,
                                    reason=f'{len(usable)} different artist IDs are credited under this name; a person must choose')
        row = stored.get(key)
        if row and (row['status'] == 'conflict' or (row['provenance'] == RECORDING_PROVENANCE and row['status'] == decision.status
                                                    and row['mb_artist_id'] == decision.mb_id)):
            summary['unchanged'] += 1
            continue
        pending.append((shown[key], decision))
        summary['linked' if decision.status == LINKED else 'ambiguous'] += 1
    if pending:
        ArtistLinks(database).record_many(pending, looked_up_at=clock())
    return summary


def distinct_names(database) -> list[str]:
    """Primary and featured names, one display form per normalised key, in library order."""
    with database.read() as db:
        credits = [r[0] for r in db.execute("SELECT DISTINCT artist FROM tracks WHERE artist<>'' ORDER BY artist").fetchall()]
    known = known_artists(credits)
    seen, names = set(), []
    for credit in credits:
        parsed = analyse_credit(credit, known=known)
        for name in (parsed.primary, *parsed.collaborators):
            key = canonical_key(name)
            if key and key not in seen:
                seen.add(key)
                names.append(name)
    return names


class ArtistLookup:
    def __init__(self, database, client, *, force: bool = False, clock=time.time):
        self.database = database
        self.client = client
        self.force = force
        self.clock = clock

    def run(self, limit: int | None = None) -> dict:
        link_recording_artists(self.database, clock=self.clock)   # identities the approved recordings already prove
        links = ArtistLinks(self.database)
        stored = links.all()  # read once; each answer is written in batches so progress survives an interruption
        summary = {'looked_up': 0, 'linked': 0, 'suggested': 0, 'ambiguous': 0, 'no_match': 0, 'failed': 0, 'skipped': 0}
        pending = []
        for name in distinct_names(self.database):
            if limit is not None and summary['looked_up'] >= limit:
                break
            if not self.force and canonical_key(name) in stored:
                summary['skipped'] += 1
                continue
            try:
                hits = self.client.search_artists(name)
            except APIError:
                summary['failed'] += 1
                break  # the provider is unavailable; do not keep calling it
            candidates = [ArtistCandidate(mb_id=h['mb_artist_id'], name=h['name'], score=int(h.get('score') or 0),
                                          aliases=tuple(h.get('aliases') or ()),
                                          disambiguation=h.get('disambiguation') or '') for h in hits]
            decision = decide_link(name, candidates)
            pending.append((name, decision))
            summary['looked_up'] += 1
            summary[decision.status] += 1
            if len(pending) >= BATCH:
                links.record_many(pending, looked_up_at=self.clock())
                pending = []
        if pending:
            links.record_many(pending, looked_up_at=self.clock())
        return summary
