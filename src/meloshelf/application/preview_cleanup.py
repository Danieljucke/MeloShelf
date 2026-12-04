"""Delete only finished scan jobs explicitly created for an organization preview.

Track rows, organization journals, staged files, and all other job kinds are outside
this whitelist. Preview scan jobs are expendable once finished: the organizer builds
its own durable run and never resumes a completed preview scan.
"""
import json
import time

SETTING = 'preview_cleanup_at'


class PreviewCleanup:
    def __init__(self, database, store, *, clock=time.time):
        self.database, self.store, self.clock = database, store, clock

    @staticmethod
    def _eligible(db):
        rows = db.execute("SELECT id, params, state FROM jobs WHERE kind='scan'").fetchall()
        return [row['id'] for row in rows
                if row['state'] == 'completed'
                and json.loads(row['params'] or '{}').get('purpose') == 'organize_preview']

    def preview(self):
        with self.database.read() as db:
            ids = self._eligible(db)
            items = sum(db.execute('SELECT COUNT(*) FROM job_items WHERE job_id=?', (job_id,)).fetchone()[0]
                        for job_id in ids)
            size = sum(db.execute('SELECT COALESCE(SUM(length(CAST(path AS BLOB))+length(CAST(code AS BLOB))+'
                                  'length(CAST(detail AS BLOB))),0) FROM job_items WHERE job_id=?',
                                  (job_id,)).fetchone()[0] for job_id in ids)
        return {'obsolete_previews': len(ids), 'abandoned_sessions': 0,
                'temporary_bytes': size, 'preview_items': items,
                'last_cleanup_at': self.store.get_setting(SETTING, None),
                'preserved': ['audio files', 'organized music', 'songs awaiting review', 'metadata corrections',
                              'artist and album identities', 'saved artwork', 'credentials', 'active jobs',
                              'move journals', 'staged audio', 'the library database']}

    def clear(self):
        with self.database.write() as db:
            ids = self._eligible(db)
            for job_id in ids:
                db.execute('DELETE FROM job_items WHERE job_id=?', (job_id,))
                db.execute('DELETE FROM jobs WHERE id=? AND kind=?', (job_id, 'scan'))
        if ids:
            self.store.set_setting(SETTING, self.clock())
        return {'cleared_previews': len(ids), 'abandoned_sessions': 0, 'remaining': self.preview()}
