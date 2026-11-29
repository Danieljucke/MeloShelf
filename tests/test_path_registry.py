"""Re-keying saved paths: Windows-style paths inside JSON lists, collisions, and the one-file move.

The paths are written out explicitly, so these tests mean the same thing on any operating system: a stored JSON list holds
backslashes doubled, and a folder rename must still find and rewrite every entry.
"""
import json

from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.path_registry import legacy_records_under, rekey_folder, rekey_path

OLD = 'C:\\Music\\Organized\\' + '\u00c0 v\u00e9rifier'          # the legacy folder, with non-ASCII as stored by the app
NEW = 'C:\\Music\\Organized\\Songs to check'
OTHER = 'C:\\Elsewhere\\b.mp3'


def database(tmp_path):
    db = Database(tmp_path / 'lib.sqlite3')
    db.initialize()
    return db


def insert_metadata(db, key, paths):
    with db.write() as conn:
        conn.execute("INSERT INTO metadata_decisions(key,folder,field,original,classification,paths) VALUES(?,?,?,?,?,?)",
                     (key, 'f', 'artist', 'x', 'c', json.dumps(paths)))


def insert_link(db, credit, tracks):
    with db.write() as conn:
        conn.execute("INSERT INTO artist_link_decisions(credit_key,action,at,tracks) VALUES(?,?,?,?)",
                     (credit, 'accept', 1.0, json.dumps(tracks)))


def stored(db, sql, arg=None):
    with db.read() as conn:
        return json.loads(conn.execute(sql, (arg,) if arg is not None else ()).fetchone()[0])


def test_json_paths_with_backslashes_follow_the_folder_rename(tmp_path):
    db = database(tmp_path)
    insert_metadata(db, 'k1', [OLD + '\\Artist\\a.mp3', OTHER])
    insert_metadata(db, 'k2', [OTHER])
    insert_link(db, 'credit', [OLD + '\\Artist\\c.mp3', OLD + '\\Artist\\d.mp3'])

    with db.write() as conn:
        assert rekey_folder(conn, OLD, NEW) == 2      # two JSON lists changed; k2 names nothing legacy

    assert stored(db, 'SELECT paths FROM metadata_decisions WHERE key=?', 'k1') == [NEW + '\\Artist\\a.mp3', OTHER]
    assert stored(db, 'SELECT paths FROM metadata_decisions WHERE key=?', 'k2') == [OTHER]
    assert stored(db, 'SELECT tracks FROM artist_link_decisions WHERE credit_key=?', 'credit') == \
        [NEW + '\\Artist\\c.mp3', NEW + '\\Artist\\d.mp3']
    with db.read() as conn:
        assert legacy_records_under(conn, OLD) is False, 'nothing legacy is left, so the probe finds nothing'


def test_the_probe_sees_a_legacy_json_path_written_with_backslashes(tmp_path):
    db = database(tmp_path)
    insert_metadata(db, 'k1', [OLD + '\\Artist\\a.mp3'])
    with db.read() as conn:
        assert legacy_records_under(conn, OLD) is True


def test_rekey_path_moves_one_file_inside_json_lists_with_backslashes(tmp_path):
    db = database(tmp_path)
    old_file, new_file = OLD + '\\Artist\\a.mp3', NEW + '\\Artist\\a.mp3'
    insert_metadata(db, 'k1', [old_file, OTHER])
    insert_link(db, 'credit', [old_file])

    rekey_path(db, old_file, new_file, size=1, mtime_ns=1)

    assert stored(db, 'SELECT paths FROM metadata_decisions WHERE key=?', 'k1') == [new_file, OTHER]
    assert stored(db, 'SELECT tracks FROM artist_link_decisions WHERE credit_key=?', 'credit') == [new_file]


def test_a_derived_duplicate_is_replaced_and_user_records_are_never_lost_on_a_collision(tmp_path):
    db = database(tmp_path)
    legacy_file, current_file = OLD + chr(92) + 'a.mp3', NEW + chr(92) + 'a.mp3'
    with db.write() as conn:
        for path, title in ((legacy_file, 'legacy'), (current_file, 'current')):
            conn.execute("INSERT INTO tracks(path,extension,size,mtime_ns,title,artist,album,status) "
                         "VALUES(?,?,?,?,?,?,?,'tagged')", (path, '.mp3', 1, 1, title, '', ''))
            conn.execute('INSERT INTO manual_identities(path,size,mtime_ns,title,artist,album,created_at) VALUES(?,?,?,?,?,?,?)',
                         (path, 1, 1, title, 'A', '', 1.0))
            conn.execute("INSERT INTO human_labels(path,label,labeled_at,corrected_title) VALUES(?,'correct',1.0,?)",
                         (path, title))
        conn.execute("INSERT INTO file_instances(instance_id,path,size,mtime_ns,state,first_seen,last_seen) "
                     "VALUES('old',?,1,1,'present',1,1)", (legacy_file,))
        conn.execute("INSERT INTO file_instances(instance_id,path,size,mtime_ns,state,first_seen,last_seen) "
                     "VALUES('new',?,1,1,'present',1,1)", (current_file,))

    with db.write() as conn:
        rekey_folder(conn, OLD, NEW)

    with db.read() as conn:
        assert [r['title'] for r in conn.execute('SELECT title FROM tracks')] == ['current'], 'a derived duplicate goes'
        assert conn.execute('SELECT COUNT(*) FROM manual_identities WHERE path=?', (legacy_file,)).fetchone()[0] == 1,             'the legacy manual identity is kept'
        assert conn.execute('SELECT COUNT(*) FROM manual_identities').fetchone()[0] == 2
        assert conn.execute('SELECT COUNT(*) FROM human_labels WHERE path=?', (legacy_file,)).fetchone()[0] == 1,             'the legacy human label is kept'
        assert conn.execute("SELECT instance_id FROM file_instances WHERE state='present'").fetchall()[0][0] == 'new'
        assert conn.execute("SELECT state FROM file_instances WHERE instance_id='old'").fetchone()[0] == 'superseded'
        assert legacy_records_under(conn, OLD) is True, 'the kept user records still name the legacy path'
