"""Linking a credit to a MusicBrainz artist ID. Pure rules.

Candidates are considered only when their normalised primary name or one of their aliases equals the credit's
normalised name and the score is at least SUGGEST_SCORE. Then:

* two or more distinct artist IDs among those candidates -> ambiguous; no link, a person must choose;
* a primary-name match scoring at least AUTO_SCORE, with no competing ID -> linked automatically;
* any other single-ID match (an alias, or a lower score) -> suggested; stored for review, never grouped on.

Similar names never link, and distinct IDs are never merged because their names are alike.
"""
from dataclasses import dataclass, field, replace

from meloshelf.domain.artists import canonical_key

SUGGEST_SCORE = 80
AUTO_SCORE = 95
LINKED, SUGGESTED, AMBIGUOUS, NO_MATCH = 'linked', 'suggested', 'ambiguous', 'no_match'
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
    candidates: tuple = field(default=())   # every candidate the provider returned, as plain dicts


def describe(candidates) -> tuple:
    return tuple({'mb_artist_id': c.mb_id, 'name': c.name, 'score': c.score, 'aliases': list(c.aliases),
                  'disambiguation': c.disambiguation} for c in candidates)


def decide_link(credit: str, candidates) -> LinkDecision:
    candidates = list(candidates)
    return replace(_decide(credit, candidates), candidates=describe(candidates))


def _decide(credit: str, candidates) -> LinkDecision:
    key = canonical_key(credit)
    if not key:
        return LinkDecision(NO_MATCH, reason='the credit is empty')
    primary, alias = [], []
    for candidate in candidates:
        if candidate.score < SUGGEST_SCORE:
            continue
        if canonical_key(candidate.name) == key:
            primary.append(candidate)
        elif any(canonical_key(a) == key for a in candidate.aliases):
            alias.append(candidate)
    matches = primary + alias
    if not matches:
        return LinkDecision(NO_MATCH, reason='no candidate has this name or alias with a usable score')
    ids = {c.mb_id for c in matches}
    if len(ids) > 1:
        return LinkDecision(AMBIGUOUS, reason=f'{len(ids)} different artists share this name; a person must choose',
                            matched=tuple(sorted(ids)))
    best = max(primary, key=lambda c: c.score) if primary else None
    if best is not None and best.score >= AUTO_SCORE:
        return LinkDecision(LINKED, mb_id=best.mb_id, name=best.name, reason='name matches')
    chosen = best or max(alias, key=lambda c: c.score)
    how = 'name matches at a score below the automatic threshold' if best is not None else 'alias matches'
    return LinkDecision(SUGGESTED, mb_id=chosen.mb_id, name=chosen.name, reason=how)


ACCEPTED, REJECTED = 'accepted', 'rejected'
HUMAN_ACTIONS = ('accept', 'reject', 'review')


def active_decisions(decisions) -> list[dict]:
    """Decisions that still stand: undo removes the decision it names, and an undo can never be undone."""
    undone = {d['ref'] for d in decisions if d['action'] == 'undo'}
    return [d for d in sorted(decisions, key=lambda d: d['id'])
            if d['action'] in HUMAN_ACTIONS and d['id'] not in undone]


def in_scope(decision: dict, album_key) -> bool:
    """A scoped decision applies only to the albums it names; an unscoped (legacy) decision applies everywhere."""
    scope = decision.get('scope') or []
    if not scope:
        return True
    return album_key is not None and album_key in scope


def effective_link(row, decisions, album_key=None) -> tuple:
    """The link that applies to a credit on one album: the latest standing human decision in scope, otherwise the
    provider's strong link, otherwise nothing. Returns (state, mb_artist_id), state one of accepted, rejected,
    linked or None. A rejected provider link is reported as rejected, so grouping never uses it."""
    standing = [d for d in active_decisions(decisions)
                if d['action'] in ('accept', 'reject') and in_scope(d, album_key)]
    if standing:
        last = standing[-1]
        return (ACCEPTED if last['action'] == 'accept' else REJECTED), last['mb_artist_id']
    if row and row.get('status') == 'linked' and row.get('mb_artist_id'):
        return 'linked', row['mb_artist_id']
    return None, None
