"""Keeps everything MeloShelf knows about a file attached to it when the file moves.

A decision, a recognition result, a human label or a manual identity belongs to a physical file, not to a path. When the
organizer moves a file, this re-keys each path-keyed record in ONE transaction so nothing is lost and the file keeps its
instance id. It only ever writes MeloShelf's own tables, never a music file.
"""
import json
import time

_KEYED = ('match_results', 'fallback_results', 'human_labels', 'human_version_labels', 'manual_identities')


def _swap_in_json(connection, table: str, column: str, old: str, new: str) -> None:
    rows = connection.execute(f"SELECT rowid, {column} FROM {table} WHERE {column} LIKE ?", (f'%{old}%',)).fetchall()
    for row in rows:
        try:
            values = json.loads(row[column] or '[]')
        except ValueError:
            continue
        if isinstance(values, list) and old in values:
            connection.execute(f'UPDATE {table} SET {column}=? WHERE rowid=?',
                               (json.dumps([new if v == old else v for v in values], ensure_ascii=False), row['rowid']))


def rekey_path(database, old: str, new: str, *, size: int, mtime_ns: int, tags: dict | None = None) -> None:
    """Idempotent: running it twice, or after the file already moved, changes nothing further."""
    with database.write() as db:
        if old != new:
            db.execute('DELETE FROM tracks WHERE path=?', (new,))                  # a stale row for the place it now fills
        db.execute('UPDATE tracks SET path=?, size=?, mtime_ns=? WHERE path=?', (new, size, mtime_ns, old))
        for field in ('title', 'artist', 'album'):
            if tags and tags.get(field):
                db.execute(f'UPDATE tracks SET {field}=? WHERE path=?', (tags[field], new))
        for table in _KEYED:
            if old != new:
                db.execute(f'DELETE FROM {table} WHERE path=?', (new,))
            db.execute(f'UPDATE {table} SET path=? WHERE path=?', (new, old))
        db.execute('UPDATE match_results SET file_size=?, file_mtime_ns=? WHERE path=?', (size, mtime_ns, new))
        db.execute('UPDATE manual_identities SET size=?, mtime_ns=? WHERE path=?', (size, mtime_ns, new))
        instance = db.execute("SELECT instance_id FROM file_instances WHERE path=? AND state='present'", (old,)).fetchone()
        if old != new:
            if db.execute("SELECT 1 FROM file_instances WHERE path=? AND state='present'", (new,)).fetchone():
                db.execute("DELETE FROM file_instances WHERE path=? AND state='present'", (new,))
            db.execute("""UPDATE file_instances SET path=?, size=?, mtime_ns=?, fingerprint=NULL, last_seen=?
                          WHERE path=? AND state='present'""", (new, size, mtime_ns, time.time(), old))
            if instance:
                db.execute('INSERT INTO file_instance_history(instance_id,path,at,reason) VALUES(?,?,?,?)',
                           (instance['instance_id'], new, time.time(), 'moved by the organizer'))
        else:
            db.execute("UPDATE file_instances SET size=?, mtime_ns=?, fingerprint=NULL WHERE path=? AND state='present'",
                       (size, mtime_ns, new))
        if old != new:
            _swap_in_json(db, 'metadata_decisions', 'paths', old, new)
            _swap_in_json(db, 'artist_link_decisions', 'tracks', old, new)


# Tables whose path column is the key of a record about one file. Each entry: the table, and whether its path is unique.
_FOLDER_KEYED = (('tracks', True), ('match_results', True), ('fallback_results', True), ('human_labels', True),
                 ('human_version_labels', True), ('manual_identities', True), ('file_instances', False),
                 ('file_instance_history', False))
_FOLDER_LISTS = (('metadata_decisions', 'paths'), ('artist_link_decisions', 'tracks'))


def _respelled(path: str, old_root: str, new_root: str) -> str | None:
    """``path`` spelled under ``new_root`` when it lies under ``old_root``; None otherwise."""
    if not isinstance(path, str) or len(path) <= len(old_root) or not path.startswith(old_root):
        return None
    if path[len(old_root)] not in (chr(92), '/'):
        return None
    return new_root + path[len(old_root):]


def _respell_list(values, old_root: str, new_root: str) -> tuple[list, bool]:
    out, changed = [], False
    for value in values:
        new = _respelled(value, old_root, new_root)
        out.append(new if new is not None else value)
        changed = changed or new is not None
    return out, changed


def rekey_folder(connection, old_root: str, new_root: str) -> int:
    """Re-key every path-keyed record under ``old_root`` to ``new_root`` inside the caller's transaction, when a whole
    folder is renamed. Nothing is deleted or overwritten: a record whose new path is already taken in a unique table is
    left where it is. Returns the number of records moved. Running it again after it finished moves nothing."""
    moved = 0
    head = len(old_root) + 1
    for table, unique in _FOLDER_KEYED:
        paths = connection.execute(f'SELECT DISTINCT path FROM {table} WHERE substr(path,1,?) IN (?,?)',
                                   (head, old_root + chr(92), old_root + '/')).fetchall()
        for row in paths:
            new = _respelled(row['path'], old_root, new_root)
            if new is None or (unique and connection.execute(f'SELECT 1 FROM {table} WHERE path=?', (new,)).fetchone()):
                continue
            moved += connection.execute(f'UPDATE {table} SET path=? WHERE path=?', (new, row['path'])).rowcount
    for table, column in _FOLDER_LISTS:
        for row in connection.execute(f'SELECT rowid AS rid, {column} AS value FROM {table} WHERE instr({column}, ?) > 0',
                                      (old_root,)).fetchall():
            try:
                values = json.loads(row['value'] or '[]')
            except ValueError:
                continue
            if not isinstance(values, list):
                continue
            values, changed = _respell_list(values, old_root, new_root)
            if changed:
                connection.execute(f'UPDATE {table} SET {column}=? WHERE rowid=?',
                                   (json.dumps(values, ensure_ascii=False), row['rid']))
                moved += 1
    return moved


def rekey_json_setting(connection, key: str, old_root: str, new_root: str) -> bool:
    """Re-spell the paths held in one JSON list setting (for example the dismissed review songs)."""
    row = connection.execute('SELECT value FROM app_settings WHERE key=?', (key,)).fetchone()
    if not row:
        return False
    try:
        values = json.loads(row['value'])
    except ValueError:
        return False
    if not isinstance(values, list):
        return False
    values, changed = _respell_list(values, old_root, new_root)
    if changed:
        connection.execute('UPDATE app_settings SET value=? WHERE key=?', (json.dumps(values), key))
    return changed
