"""Stores what a person's saved fixes taught about file names. See meloshelf.domain.name_learning for the rules."""
import os
import time

from meloshelf.domain.name_learning import KINDS, learned_noise, lessons_from, preferred_order


def folder_key(path: str) -> str:
    """The folder a file sits in, written the same way whatever the slashes or letter case."""
    return os.path.normcase(os.path.dirname(path)).replace('\\', '/')


class NameLessons:
    def __init__(self, database, clock=time.time):
        self.database = database
        self.clock = clock

    def learn(self, batch_id: str, fixes: list[dict]) -> int:
        """Record the lessons of saved fixes: [{'path', 'name', 'title', 'artist'}]. Returns how many were recorded."""
        rows = []
        for fix in fixes:
            for lesson in lessons_from(fix['name'], fix['title'], fix['artist']):
                folder = (fix.get('scope') or folder_key(fix['path'])) if lesson['kind'] == 'order' else ''
                rows.append((lesson['kind'], folder, lesson['key'], lesson['value'], fix['path'], batch_id, self.clock()))
        if rows:
            with self.database.write() as db:
                db.executemany('INSERT INTO name_lessons(kind,folder,key,value,path,batch_id,at) VALUES(?,?,?,?,?,?,?)', rows)
        return len(rows)

    def forget_batch(self, batch_id: str) -> None:
        if batch_id:
            with self.database.write() as db:
                db.execute('DELETE FROM name_lessons WHERE batch_id=?', (batch_id,))

    def forget(self, kind: str, key: str) -> int:
        """Forget one lesson from Settings: an order by its folder, a noise or a spelling by its key."""
        if kind not in KINDS or not key:
            return 0
        column = 'folder' if kind == 'order' else 'key'
        with self.database.write() as db:
            return db.execute(f'DELETE FROM name_lessons WHERE kind=? AND {column}=?', (kind, key)).rowcount

    def _rows(self) -> list[dict]:
        with self.database.read() as db:
            return [dict(r) for r in db.execute('SELECT * FROM name_lessons ORDER BY id').fetchall()]

    def active(self) -> dict:
        """What is in use now: {'order': {folder: order}, 'noise': {key: text}, 'spelling': {key: artist}}."""
        rows = self._rows()
        orders: dict = {}
        for row in rows:
            if row['kind'] == 'order':
                orders.setdefault(row['folder'], []).append(row['value'])
        spelling = {}
        for row in rows:
            if row['kind'] == 'spelling':
                spelling[row['key']] = row['value']                 # the latest fix wins
        return {'order': {f: o for f, o in ((f, preferred_order(v)) for f, v in orders.items()) if o},
                'noise': learned_noise([r for r in rows if r['kind'] == 'noise']),
                'spelling': spelling}

    def listing(self) -> list[dict]:
        """Lessons in use, for Settings: kind, key (to forget it), text to show and how many fixes taught it."""
        rows = self._rows()
        active = self.active()
        out = []
        for folder, order in sorted(active['order'].items()):
            taught = [r for r in rows if r['kind'] == 'order' and r['folder'] == folder and r['value'] == order]
            shown = os.path.basename(folder.replace('\\', '/').rstrip('/')) or folder
            out.append({'kind': 'order', 'key': folder, 'folder': shown, 'value': order, 'files': len(taught)})
        for key, text in sorted(active['noise'].items()):
            files = len({r['path'] for r in rows if r['kind'] == 'noise' and r['key'] == key})
            out.append({'kind': 'noise', 'key': key, 'value': text, 'files': files})
        for key, artist in sorted(active['spelling'].items()):
            seen = next((r for r in rows if r['kind'] == 'spelling' and r['key'] == key), None)
            files = len({r['path'] for r in rows if r['kind'] == 'spelling' and r['key'] == key})
            out.append({'kind': 'spelling', 'key': key, 'value': artist, 'from': _spelled_in(seen), 'files': files})
        return out


def _spelled_in(row) -> str:
    """How the file name spelled the artist, read back from the file the lesson came from."""
    if not row:
        return ''
    from meloshelf.domain.filename_order import sides
    from meloshelf.domain.artists import canonical_key
    split = sides(os.path.basename(row['path'])) or ()
    return next((side for side in split if canonical_key(side) == row['key']), '')
