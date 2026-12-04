"""Persisted fallback results. Kept apart from the acoustic results (match_results) so the two can never be confused."""
import json
import time


class FallbackStore:
    def __init__(self, database):
        self.database = database

    def put(self, path: str, level: str, data: dict) -> None:
        with self.database.write() as db:
            db.execute('INSERT OR REPLACE INTO fallback_results(path,level,data,created_at) VALUES(?,?,?,?)',
                       (path, level, json.dumps(data, ensure_ascii=False), time.time()))

    def get(self, path: str) -> dict | None:
        with self.database.read() as db:
            row = db.execute('SELECT * FROM fallback_results WHERE path=?', (path,)).fetchone()
        if row is None:
            return None
        return {'path': row['path'], 'level': row['level'], **json.loads(row['data']), 'created_at': row['created_at']}

    def get_many(self, paths) -> dict:
        """{path: stored answer} for the given paths, read in one query."""
        wanted = set(paths)
        with self.database.read() as db:
            rows = db.execute('SELECT * FROM fallback_results').fetchall()
        return {r['path']: {'path': r['path'], 'level': r['level'], **json.loads(r['data']), 'created_at': r['created_at']}
                for r in rows if r['path'] in wanted}

    def set_rejected(self, paths, rejected: bool) -> int:
        """Mark the stored answers for these songs as rejected by the person (or reconsidered). The answer stays, so the song is
        not looked up again; it is only no longer offered. Returns how many answers changed."""
        changed = 0
        with self.database.write() as db:
            for path in set(paths):
                row = db.execute('SELECT data FROM fallback_results WHERE path=?', (path,)).fetchone()
                if row is None:
                    continue
                data = json.loads(row['data'])
                if bool(data.get('rejected')) == bool(rejected):
                    continue
                data['rejected'] = bool(rejected)
                db.execute('UPDATE fallback_results SET data=? WHERE path=?', (json.dumps(data, ensure_ascii=False), path))
                changed += 1
        return changed

    def answered(self) -> set[str]:
        with self.database.read() as db:
            return {r[0] for r in db.execute('SELECT path FROM fallback_results')}
