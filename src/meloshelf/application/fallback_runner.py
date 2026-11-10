"""Runs the metadata fallback over files without an acoustic match.

Durable and resumable: each answered file is stored at once, and a later run skips answered files. Files with
an acoustic match are never searched. Offline runs send nothing. A provider failure leaves the file unanswered,
so a later run can try again. Cancellation stops between files and keeps what is already stored.
"""
import dataclasses
import os
import re

from meloshelf.domain.fallback import evaluate_fallback, parse_filename
from meloshelf.infrastructure.fallback_store import FallbackStore


class FallbackRunner:
    def __init__(self, database, service, *, should_cancel=None):
        self.database = database
        self.service = service
        self.should_cancel = should_cancel or (lambda: False)
        self.store = FallbackStore(database)

    def _pending(self, limit: int) -> list[dict]:
        answered = self.store.answered()
        with self.database.read() as db:
            rows = db.execute('''SELECT t.path, t.title, t.artist FROM tracks t
                                 LEFT JOIN match_results m ON m.path = t.path
                                 WHERE (m.path IS NULL OR m.data NOT LIKE '%"recording_id"%')
                                 ORDER BY t.path''').fetchall()
        pending = [dict(r) for r in rows if r['path'] not in answered]
        return pending[:max(0, limit)]

    def run(self, *, limit: int = 25) -> dict:
        summary = {'examined': 0, 'suggested': 0, 'unidentified': 0, 'provider_failed': 0,
                   'offline_skipped': 0, 'cancelled': False}
        for row in self._pending(limit):
            if self.should_cancel():
                summary['cancelled'] = True
                break
            summary['examined'] += 1
            name = os.path.basename(row['path'].replace('\\', '/'))
            parsed = parse_filename(name)
            # The filename is preferred; the file's own tags fill in what the filename does not say.
            parsed = dataclasses.replace(parsed, title=parsed.title or row['title'] or '',
                                         artist=parsed.artist or row['artist'] or '')
            # Search with the base title; bracketed descriptors are compared when the candidates are scored.
            base = re.sub(r'\s*[\(\[][^\)\]]*[\)\]]', '', parsed.title).strip() or parsed.title
            candidates = self.service.search(base, parsed.artist)
            if candidates is None:
                if self.service.last_error == 'offline':
                    summary['offline_skipped'] += 1
                else:
                    summary['provider_failed'] += 1
                continue
            outcome = evaluate_fallback(parsed, None, candidates)
            self.store.put(row['path'], outcome.level, {
                'query': {'title': parsed.title, 'artist': parsed.artist, 'featured': list(parsed.featured),
                          'version_terms': list(parsed.version_terms), 'removed': list(parsed.removed)},
                'candidate_count': len(candidates), 'reason': outcome.reason,
                'chosen': outcome.chosen, 'evidence': list(outcome.evidence),
                'version_pending': outcome.version_pending, 'alternatives': list(outcome.alternatives),
                'acoustically_verified': False,
            })
            summary['suggested' if outcome.level == 'METADATA_SUGGESTED' else 'unidentified'] += 1
        return summary
