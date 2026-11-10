"""Linking a credit to a MusicBrainz artist ID. Pure rules.

A credit links only when a candidate with a strong score has the same normalised name, or lists the same
normalised name as an alias, and every such candidate carries the same artist ID. Similar names never link.
Two distinct IDs are never chosen from name evidence: that is reported as ambiguous and left for a person.
"""
from dataclasses import dataclass, field

from meloshelf.domain.artists import canonical_key

STRONG_SCORE = 90
LINKED, AMBIGUOUS, NO_MATCH = 'linked', 'ambiguous', 'no_match'
PROVENANCE = 'musicbrainz'


@dataclass(frozen=True)
class ArtistCandidate:
    mb_id: str
    name: str
    score: int
    aliases: tuple = ()
    disambiguation: str = ''


@dataclass(frozen=True)
class LinkDecision:
    status: str
    mb_id: str | None = None
    name: str = ''
    provenance: str = PROVENANCE
    reason: str = ''
    matched: tuple = field(default=())


def decide_link(credit: str, candidates) -> LinkDecision:
    key = canonical_key(credit)
    if not key:
        return LinkDecision(NO_MATCH, reason='the credit is empty')
    matches = []
    for candidate in candidates:
        if candidate.score < STRONG_SCORE:
            continue
        if canonical_key(candidate.name) == key:
            matches.append((candidate, 'name matches'))
        elif any(canonical_key(alias) == key for alias in candidate.aliases):
            matches.append((candidate, 'alias matches'))
    if not matches:
        return LinkDecision(NO_MATCH, reason='no strong candidate has this name or alias')
    ids = {candidate.mb_id for candidate, _ in matches}
    if len(ids) > 1:
        return LinkDecision(AMBIGUOUS, reason=f'{len(ids)} different artists share this name; a person must choose',
                            matched=tuple(sorted(ids)))
    chosen, how = matches[0]
    return LinkDecision(LINKED, mb_id=chosen.mb_id, name=chosen.name, reason=how)
