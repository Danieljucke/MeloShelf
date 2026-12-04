"""Field-level metadata facts and their precedence. Pure: no I/O.

A fact is one value for one field of one entity, from one provider, with the evidence for it. Levels (lower wins):

1. HUMAN      a person's own input (manual identity, saved correction)
2. ACOUSTIC   the acoustically approved MusicBrainz recording
3. VERIFIED   the one MusicBrainz release the approved recordings of an album agree on
4. AGREEMENT  independent providers agreeing (reserved; no such provider is enabled)
5. TEXT       a text-only suggestion (never stored as a fact by the release enrichment)

Status:
* current    the value that applies, as far as providers go
* suggested  plausible but not confirmed (several editions, a version mismatch, a position listed twice); never applied
* conflict   disagrees with a higher-precedence fact or with the file's own tag; the other value is kept

Nothing here writes a tag. Genre is a known field but no provider fills it: MusicBrainz genres are supplementary data
under CC BY-NC-SA, and their reuse in this application has not been cleared.
"""
from dataclasses import dataclass, field as dataclass_field, replace

from meloshelf.domain.artists import canonical_key

HUMAN, ACOUSTIC, VERIFIED, AGREEMENT, TEXT = 1, 2, 3, 4, 5
CURRENT, SUGGESTED, CONFLICT = 'current', 'suggested', 'conflict'
STATUSES = (CURRENT, SUGGESTED, CONFLICT)
FIELDS = ('title', 'artist', 'artist_ids', 'album', 'albumartist', 'albumartist_ids', 'recording_id', 'release_id',
          'release_group_id', 'date', 'year', 'original_year', 'tracknumber', 'tracktotal', 'discnumber', 'disctotal',
          'isrc', 'duration', 'release_type', 'release_secondary_types', 'release_status', 'media_format', 'edition',
          'genre')
NUMERIC = frozenset({'tracknumber', 'tracktotal', 'discnumber', 'disctotal'})
YEARS = frozenset({'year', 'original_year'})


@dataclass(frozen=True)
class Fact:
    entity_kind: str
    entity_key: str
    field: str
    value: str
    provider: str = 'musicbrainz'
    provider_id: str = ''
    level: int = VERIFIED
    status: str = CURRENT
    evidence: dict = dataclass_field(default_factory=dict, compare=False)
    source_url: str = ''
    retrieved_at: float = 0.0


def same_value(field_name: str, a, b) -> bool:
    """Equal for this field: numbers by value ('03' == '3'), years by their first four digits, text by canonical_key."""
    a, b = str(a or '').strip(), str(b or '').strip()
    if field_name in NUMERIC:
        head_a, head_b = a.split('/')[0].strip(), b.split('/')[0].strip()
        if head_a.isdigit() and head_b.isdigit():
            return int(head_a) == int(head_b)
    if field_name in YEARS or field_name == 'date' and (len(a) == 4 or len(b) == 4):
        return a[:4] == b[:4]
    if field_name in ('title', 'artist', 'album', 'albumartist'):
        return canonical_key(a) == canonical_key(b)
    return a == b


def settle(new: Fact, existing, *, tag_value: str = '') -> Fact:
    """The status ``new`` may take next to the facts already stored for the same field.

    A current higher-precedence fact (lower level) from another provider with a different value makes ``new`` a conflict,
    even when ``new`` was only a suggestion. Otherwise a suggestion stays a suggestion. A non-empty file tag with a
    different value makes a would-be current fact a conflict. Otherwise ``new`` is current."""
    higher = [f for f in existing if f.field == new.field and f.provider != new.provider and f.status == CURRENT
              and f.level < new.level]
    against = next((f for f in higher if not same_value(new.field, f.value, new.value)), None)
    if against is not None:
        return replace(new, status=CONFLICT, evidence={**new.evidence, 'conflicts_with': against.provider,
                                                       'kept_value': against.value})
    if new.status == SUGGESTED:
        return new
    if str(tag_value or '').strip() and not same_value(new.field, tag_value, new.value):
        return replace(new, status=CONFLICT, evidence={**new.evidence, 'tag_value': str(tag_value).strip()})
    return replace(new, status=CURRENT)


def chosen_candidate(candidates, selected_id: str):
    """The candidate an approved result stands for: the one a person chose, else (nothing chosen) the top one."""
    candidates = list(candidates or [])
    if selected_id:
        return next((c for c in candidates if c.get('recording_id') == selected_id), None)
    return candidates[0] if candidates else None
