"""Library-level metadata analysis: reads indexed tracks and their stored candidates, groups them by folder,
and returns correction groups with their scoped decision keys. Read-only with respect to the library.
"""
import json
import posixpath

from meloshelf.domain.metadata import MetaRecord, analyse_folder
from meloshelf.infrastructure.metadata_store import MetadataStore

ACOUSTIC = 'ACOUSTICALLY_MATCHED'


def _folder(path: str) -> str:
    return posixpath.dirname(path.replace('\\', '/'))


class MetadataService:
    def __init__(self, database):
        self.database = database

    def records(self, folder: str | None = None) -> list[MetaRecord]:
        with self.database.read() as db:
            rows = db.execute('''SELECT t.path, t.title, t.artist, t.album, m.data
                                 FROM tracks t LEFT JOIN match_results m ON m.path = t.path''').fetchall()
        records = []
        for row in rows:
            if folder and _folder(row['path']) != folder.replace('\\', '/'):
                continue
            top = {}
            if row['data']:
                candidates = json.loads(row['data']).get('candidates') or []
                top = candidates[0] if candidates else {}
            records.append(MetaRecord(
                path=row['path'], title=row['title'] or '', artist=row['artist'] or '', album=row['album'] or '',
                candidate_artist=top.get('artist', ''), candidate_title=top.get('title', ''),
                candidate_album='', candidate_status=ACOUSTIC if top else '',
                filename=row['path'].replace('\\', '/').rsplit('/', 1)[-1]))
        return records

    def groups(self, folder: str | None = None) -> list[dict]:
        by_folder: dict[str, list[MetaRecord]] = {}
        for record in self.records(folder):
            by_folder.setdefault(_folder(record.path), []).append(record)
        out = []
        for name, records in sorted(by_folder.items()):
            report = analyse_folder(records)
            for group in report.groups:
                out.append({
                    'key': MetadataStore.key_for(name, group.field, group.original, group.classification),
                    'folder': name, 'field': group.field, 'original': group.original, 'proposed': group.proposed,
                    'classification': group.classification, 'paths': list(group.paths),
                    'confidence': group.confidence, 'individual_review': group.individual_review,
                    'reasons': list(group.reasons),
                })
        return out
