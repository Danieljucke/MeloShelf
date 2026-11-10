"""Looks up each distinct artist name once against MusicBrainz and stores the result.

Only names that have no stored result are sent (unless forced). A provider failure stops the run and stores
nothing for the names that failed; the Artists view keeps working on the heuristic grouping.
"""
import time

from meloshelf.domain.artist_identity import ArtistCandidate, decide_link
from meloshelf.domain.artists import canonical_key, is_standalone, parse_credit
from meloshelf.infrastructure.artist_identity_store import ArtistLinks
from meloshelf.infrastructure.music_api import APIError


def distinct_names(database) -> list[str]:
    """Primary and featured names, one display form per normalised key, in library order."""
    with database.read() as db:
        credits = [r[0] for r in db.execute("SELECT DISTINCT artist FROM tracks WHERE artist<>'' ORDER BY artist").fetchall()]
    known = {canonical_key(c) for c in credits if is_standalone(c)}
    seen, names = set(), []
    for credit in credits:
        parsed = parse_credit(credit, known)
        for name in parsed.primary + parsed.featured:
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
        links = ArtistLinks(self.database)
        summary = {'looked_up': 0, 'linked': 0, 'ambiguous': 0, 'no_match': 0, 'failed': 0, 'skipped': 0}
        for name in distinct_names(self.database):
            if limit is not None and summary['looked_up'] >= limit:
                break
            if not self.force and links.get(name) is not None:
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
            links.record(name, decision, looked_up_at=self.clock())
            summary['looked_up'] += 1
            summary[decision.status] += 1
        return summary
