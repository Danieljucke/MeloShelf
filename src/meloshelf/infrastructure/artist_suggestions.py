"""Human decisions on MusicBrainz identity suggestions, kept apart from the provider's evidence.

* accept: the credit is linked to one of the candidates the provider returned (never an invented ID).
* reject: that artist is not this credit. The suggestion is not offered again unless the provider's candidate set
  changes; a changed answer reopens it for review.
* review: keep it open and flag it for later.
* undo: reverses an earlier accept, reject or review. Undo itself is never undone.
Every decision is appended to artist_link_decisions. Provider rows are never edited here.
"""
import json
import time

from meloshelf.domain.artist_identity import (
    AUTO_SCORE, active_decisions, effective_link)
from meloshelf.domain.artists import canonical_key
from meloshelf.infrastructure.artist_identity_store import ArtistLinks
from meloshelf.infrastructure.repository import LibraryRepository

OPEN_STATUSES = ('ambiguous', 'suggested')


class SuggestionError(ValueError):
    """A decision was refused; the message is safe to show to the user."""


def fingerprint(candidates) -> str:
    return ','.join(sorted({c['mb_artist_id'] for c in candidates}))


class SuggestionDecisions:
    def __init__(self, database):
        self.database = database

    def events(self) -> list[dict]:
        with self.database.read() as db:
            rows = db.execute('SELECT * FROM artist_link_decisions ORDER BY id').fetchall()
        return [dict(r) for r in rows]

    def by_key(self) -> dict:
        """Every decision, grouped by normalised credit, in log order."""
        grouped = {}
        for event in self.events():
            grouped.setdefault(event['credit_key'], []).append(event)
        return grouped

    _by_key = by_key

    def effective(self, credit: str):
        row = ArtistLinks(self.database).get(credit)
        return effective_link(row, self._by_key().get(canonical_key(credit), []))

    def decide(self, credit: str, action: str, mb_artist_id: str | None = None) -> int:
        if action not in ('accept', 'reject', 'review'):
            raise SuggestionError('The action must be accept, reject or review.')
        row = ArtistLinks(self.database).get(credit)
        if row is None:
            raise SuggestionError('The provider has not answered for this name yet.')
        offered = {c['mb_artist_id'] for c in row['candidates']}
        if action in ('accept', 'reject'):
            if mb_artist_id not in offered:
                raise SuggestionError("That artist was not one of the provider's candidates for this name.")
        else:
            mb_artist_id = None
        with self.database.write() as db:
            cursor = db.execute('''INSERT INTO artist_link_decisions(credit_key,action,mb_artist_id,ref,fingerprint,at)
                                   VALUES(?,?,?,NULL,?,?)''',
                                (canonical_key(credit), action, mb_artist_id, fingerprint(row['candidates']), time.time()))
            return cursor.lastrowid

    def undo(self, event_id: int) -> int:
        with self.database.write() as db:
            rows = [dict(r) for r in db.execute('SELECT * FROM artist_link_decisions ORDER BY id').fetchall()]
            target = next((e for e in rows if e['id'] == event_id), None)
            if target is None or target['action'] == 'undo':
                raise SuggestionError('That decision cannot be undone.')
            if any(e['action'] == 'undo' and e['ref'] == event_id for e in rows):
                raise SuggestionError('That decision has already been undone.')
            cursor = db.execute('''INSERT INTO artist_link_decisions(credit_key,action,mb_artist_id,ref,fingerprint,at)
                                   VALUES(?,?,?,?,?,?)''',
                                (target['credit_key'], 'undo', None, event_id, '', time.time()))
            return cursor.lastrowid

    def open_suggestions(self, *, limit: int = 200) -> list[dict]:
        by_key = self._by_key()
        repo = LibraryRepository(self.database)
        items = []
        for row in ArtistLinks(self.database).all().values():
            if row['status'] not in OPEN_STATUSES:
                continue
            events = by_key.get(row['credit_key'], [])
            standing = active_decisions(events)
            last = [d for d in standing if d['action'] in ('accept', 'reject')]
            if last and last[-1]['action'] == 'accept':
                continue
            candidates = json.loads(row['candidates'] or '[]')
            if last and last[-1]['action'] == 'reject' and last[-1]['fingerprint'] == fingerprint(candidates):
                continue  # rejected, and the provider's answer has not changed: not offered again
            reviewed_after = any(d['action'] == 'review' and (not last or d['id'] > last[-1]['id']) for d in standing)
            recordings, total = repo.artist_recordings(row['credit'], limit=5)
            items.append({
                'credit': row['credit'], 'key': row['credit_key'], 'status': row['status'],
                'reason': row['reason'], 'candidates': candidates, 'tracks': total,
                'recordings': [{'title': r['title'], 'album': r['album'], 'path': r['path']} for r in recordings],
                'evidence': _evidence(row['status'], candidates),
                'review_later': reviewed_after, 'fingerprint': fingerprint(candidates),
            })
        items.sort(key=lambda s: (-s['tracks'], s['credit'].casefold()))
        return items[:limit]


def _evidence(status: str, candidates: list[dict]) -> list[str]:
    lines = []
    exact = [c for c in candidates if canonical_key(c['name']) and c['score'] >= 80]
    if status == 'ambiguous':
        ids = {c['mb_artist_id'] for c in exact}
        lines.append(f'{len(ids)} different artist IDs match this name; they cannot be told apart by name alone')
    top = max(candidates, key=lambda c: c['score'], default=None)
    if top is not None:
        lines.append(f"strongest candidate: {top['name']} (score {top['score']})")
        if top['score'] < AUTO_SCORE:
            lines.append(f'score is below the automatic threshold of {AUTO_SCORE}')
    lines.append('a name match does not prove identity for common names: check the recordings and collaborators')
    return lines
