"""Keeps everything MeloShelf knows about a file attached to it when the file moves.

A decision, a recognition result, a human label or a manual identity belongs to a physical file, not to a path. When the
organizer moves a file, this re-keys each path-keyed record in ONE transaction so nothing is lost and the file keeps its
instance id. It only ever writes MeloShelf's own tables, never a music file.
"""
import json
import os
import logging
import time

log = logging.getLogger(__name__)

_KEYED = ('match_results', 'fallback_results', 'human_labels', 'human_version_labels', 'manual_identities')
_SEPARATORS = (chr(92), '/')                       # Windows and POSIX spellings of a path inside a folder

# Tables whose path column is the key of a record about one file: (table, path is unique among its rows).
_FOLDER_KEYED = (('tracks', True), ('match_results', True), ('fallback_results', True), ('human_labels', True),
                 ('human_version_labels', True), ('manual_identities', True), ('file_instances', False),
                 ('file_instance_history', False))
_FOLDER_LISTS = (('metadata_decisions', 'paths'), ('artist_link_decisions', 'tracks'))
# Derived tables are recomputed from the files, so a legacy duplicate may be dropped. User-authored tables never lose a row.
_DERIVED = ('tracks', 'match_results', 'fallback_results')


def _json_forms(text: str) -> tuple[str, ...]:
    """Every way ``text`` can appear inside stored JSON: json.dumps escapes backslashes, quotes and (by default) non-ASCII."""
    return tuple({text, json.dumps(text)[1:-1], json.dumps(text, ensure_ascii=False)[1:-1]})


def _json_rows_mentioning(connection, table: str, column: str, text: str) -> list:
    """Rows of ``table`` whose JSON ``column`` contains ``text`` in any stored spelling. The caller parses them."""
    forms = _json_forms(text)
    clause = ' OR '.join(f'instr({column}, ?) > 0' for _ in forms)
    return connection.execute(f'SELECT rowid AS rid, {column} AS value FROM {table} WHERE {clause}', forms).fetchall()


def _parsed_list(raw) -> list | None:
    try:
        values = json.loads(raw or '[]')
    except (TypeError, ValueError):
        return None
    return values if isinstance(values, list) else None


def _swap_in_json(connection, table: str, column: str, old: str, new: str) -> None:
    """Exact swap of one file's path inside the JSON lists of ``table``."""
    for row in _json_rows_mentioning(connection, table, column, old):
        values = _parsed_list(row['value'])
        if values is not None and old in values:
            connection.execute(f'UPDATE {table} SET {column}=? WHERE rowid=?',
                               (json.dumps([new if v == old else v for v in values], ensure_ascii=False), row['rid']))


def rekey_path(database, old: str, new: str, *, size: int, mtime_ns: int, tags: dict | None = None) -> None:
    """Idempotent: running it twice, or after the file already moved, changes nothing further."""
    with database.write() as db:
        if (old != new and not any(db.execute(f'SELECT 1 FROM {table} WHERE path=? LIMIT 1', (old,)).fetchone()
                                  for table in ('tracks', *_KEYED)) and not
                db.execute("SELECT 1 FROM file_instances WHERE path=? AND state='present' LIMIT 1",(old,)).fetchone()):
            _swap_in_json(db, 'metadata_decisions', 'paths', old, new)
            _swap_in_json(db, 'artist_link_decisions', 'tracks', old, new)
            return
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
        if old != new:
            db.execute("UPDATE metadata_facts SET entity_key=? WHERE entity_kind='track' AND entity_key=?", (new, old))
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
        try:
            physical = os.stat(new, follow_symlinks=False)
            physical_id = f'{physical.st_dev}:{physical.st_ino}' if physical.st_ino else ''
            db.execute("UPDATE file_instances SET os_identity=? WHERE path=? AND state='present'", (physical_id, new))
        except OSError:
            pass
        if old != new:
            _swap_in_json(db, 'metadata_decisions', 'paths', old, new)
            _swap_in_json(db, 'artist_link_decisions', 'tracks', old, new)


def _respelled(path, old_root: str, new_root: str) -> str | None:
    """``path`` spelled under ``new_root`` when it lies under ``old_root``; None otherwise."""
    if not isinstance(path, str) or len(path) <= len(old_root) or not path.startswith(old_root):
        return None
    if path[len(old_root)] not in _SEPARATORS:
        return None
    return new_root + path[len(old_root):]


def _respell_list(values: list, old_root: str, new_root: str) -> tuple[list, bool]:
    out, changed = [], False
    for value in values:
        new = _respelled(value, old_root, new_root)
        out.append(new if new is not None else value)
        changed = changed or new is not None
    return out, changed


def _ranges(root: str) -> tuple[tuple[str, str], ...]:
    """Index ranges that hold every path inside ``root``, for either separator (the upper bound is the next character)."""
    return tuple((root + sep, root + chr(ord(sep) + 1)) for sep in _SEPARATORS)


def legacy_records_under(connection, old_root: str) -> bool:
    """True when any path-keyed record, or any JSON path list, still names a path under ``old_root``. Read only; the path
    indexes serve the range checks, and the JSON checks are the only full scans."""
    for table, _ in _FOLDER_KEYED:
        for lo, hi in _ranges(old_root):
            if connection.execute(f'SELECT 1 FROM {table} WHERE path >= ? AND path < ? LIMIT 1', (lo, hi)).fetchone():
                return True
    for table, column in _FOLDER_LISTS:
        if _json_rows_mentioning(connection, table, column, old_root):
            return True
    return False


def rekey_folder(connection, old_root: str, new_root: str) -> int:
    """Re-key every path-keyed record under ``old_root`` to ``new_root`` inside the caller's transaction, when a whole
    folder is renamed. A record whose new path is already taken is never overwritten: the legacy duplicate is removed (a
    file_instances row is retired as 'superseded', its history kept) and the collision is logged. Returns the number of
    records moved or retired. Running it again after it finished moves nothing."""
    moved = 0
    head = len(old_root) + 1
    for table, unique in _FOLDER_KEYED:
        paths = connection.execute(f'SELECT DISTINCT path FROM {table} WHERE substr(path,1,?) IN (?,?)',
                                   (head, old_root + chr(92), old_root + '/')).fetchall()
        for row in paths:
            old = row['path']
            new = _respelled(old, old_root, new_root)
            if new is None:
                continue
            if table == 'file_instances':
                # One present instance per path: a legacy present row whose new place is taken is superseded, its history
                # kept. Every other legacy row (already superseded or missing) then moves with the rest.
                if connection.execute("SELECT 1 FROM file_instances WHERE path=? AND state='present'", (new,)).fetchone():
                    retired = connection.execute(
                        "UPDATE file_instances SET state='superseded' WHERE path=? AND state='present'", (old,)).rowcount
                    if retired:
                        log.warning('a file already indexed at its new place; %d legacy instance(s) superseded', retired)
                        moved += retired
            elif unique and connection.execute(f'SELECT 1 FROM {table} WHERE path=?', (new,)).fetchone():
                if table in _DERIVED:
                    removed = connection.execute(f'DELETE FROM {table} WHERE path=?', (old,)).rowcount
                    log.warning('%s already had a record at the new place; %d legacy duplicate(s) removed', table, removed)
                    moved += removed
                else:
                    log.warning('%s already has a record at the new place; the legacy user record is kept untouched', table)
                continue
            moved += connection.execute(f'UPDATE {table} SET path=? WHERE path=?', (new, old)).rowcount
    for table, column in _FOLDER_LISTS:
        for row in _json_rows_mentioning(connection, table, column, old_root):
            values = _parsed_list(row['value'])
            if values is None:
                continue
            values, changed = _respell_list(values, old_root, new_root)
            if changed:
                connection.execute(f'UPDATE {table} SET {column}=? WHERE rowid=?',
                                   (json.dumps(values, ensure_ascii=False), row['rid']))
                moved += 1
    return moved


def json_setting_names_under(connection, key: str, old_root: str) -> bool:
    """True when the JSON list setting ``key`` holds a path under ``old_root``."""
    row = connection.execute('SELECT value FROM app_settings WHERE key=?', (key,)).fetchone()
    values = _parsed_list(row['value']) if row else None
    return bool(values) and any(_respelled(v, old_root, old_root) is not None for v in values)


def rekey_json_setting(connection, key: str, old_root: str, new_root: str) -> bool:
    """Re-spell the paths held in one JSON list setting (for example the dismissed review songs)."""
    row = connection.execute('SELECT value FROM app_settings WHERE key=?', (key,)).fetchone()
    if not row:
        return False
    values = _parsed_list(row['value'])
    if values is None:
        return False
    values, changed = _respell_list(values, old_root, new_root)
    if changed:
        connection.execute('UPDATE app_settings SET value=? WHERE key=?', (json.dumps(values), key))
    return changed
