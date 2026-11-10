"""Automatic recording decisions.

The MeloShelf score is a ranking heuristic, not a probability of being correct.
Automatic approval confirms only the recording identity. It never chooses an
album edition, never changes a file, and never overrides a user decision.
"""
from meloshelf.domain.matching import Evidence, assess_match

DEFAULT_THRESHOLD = 80
THRESHOLD_RANGE = (50, 100)

AUTO_APPROVED = 'AUTO_APPROVED'
USER_APPROVED = 'USER_APPROVED'
NEEDS_REVIEW = 'NEEDS_REVIEW'
REJECTED = 'REJECTED'
UNIDENTIFIED = 'UNIDENTIFIED'
EDITION_PENDING = 'EDITION_PENDING'


def _corroborated(top: Evidence) -> bool:
    """At least one independent signal agrees: the fingerprint alone is never enough."""
    return 'match' in (top.title, top.artist, top.duration)


def decide(top: Evidence | None, verdict: str, *, threshold: int = DEFAULT_THRESHOLD,
           user_decision: str = '') -> str:
    """Recording status for the best candidate, given the overall verdict."""
    if user_decision == 'rejected':
        return REJECTED
    if user_decision == 'accepted':
        return USER_APPROVED
    if top is None or verdict in ('none', 'insufficient'):
        return UNIDENTIFIED
    if verdict in ('ambiguous', 'conflict'):
        return NEEDS_REVIEW
    contradicted = top.title == 'conflict' or top.artist == 'conflict' or top.duration == 'mismatch'
    if top.score >= threshold and _corroborated(top) and not contradicted:
        return AUTO_APPROVED
    return NEEDS_REVIEW


def status_for(evidence: list[Evidence], *, threshold: int = DEFAULT_THRESHOLD, user_decision: str = '') -> str:
    """Recording status for a ranked list of candidate evidence (best first)."""
    verdict = assess_match(evidence).verdict
    return decide(evidence[0] if evidence else None, verdict, threshold=threshold, user_decision=user_decision)


def edition_state(release_count: int) -> str:
    """Several albums can contain the recording; choosing one stays with the user or later evidence."""
    return EDITION_PENDING if release_count > 1 else ''
