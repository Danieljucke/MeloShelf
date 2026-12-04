"""Migrations 28 (metadata_facts) and 29 (artwork_rejections) are additive: a v0.3.1 database (schema 27) keeps every row, and running the
step twice changes nothing. The test works on a database built in a temporary folder, never on a real library."""
import sqlite3

import pytest

from meloshelf.infrastructure.database import MIGRATIONS, SCHEMA_VERSION, Database


def build_v031(path):
    connection = sqlite3.connect(str(path), isolation_level=None)
    connection.row_factory = sqlite3.Row
    for step in MIGRATIONS[:27]:
        step(connection)
    connection.execute('PRAGMA user_version=27')
    connection.execute("INSERT INTO tracks(path,size,extension,mtime_ns,title,artist,album,year,status) "
                       "VALUES('C:/m/1.mp3',1,'.mp3',1,'Song','Artist','Album','2001','tagged')")
    connection.execute("INSERT INTO remote_cache VALUES('musicbrainz:v1:r','{}',5)")
    connection.execute("INSERT INTO match_results(path,file_size,file_mtime_ns,status,data,created_at) "
                       "VALUES('C:/m/1.mp3',1,1,'review','{\"candidates\": []}',5)")
    connection.close()


def counts(path):
    connection = sqlite3.connect(str(path))
    try:
        return {t: connection.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]
                for t in ('tracks', 'remote_cache', 'match_results')}
    finally:
        connection.close()


def test_schema_is_32():
    assert SCHEMA_VERSION == 32


def test_a_v031_database_upgrades_without_losing_rows(tmp_path):
    path = tmp_path / 'old.sqlite3'
    build_v031(path)
    before = counts(path)
    Database(path).initialize()
    assert counts(path) == before
    connection = sqlite3.connect(str(path))
    try:
        assert connection.execute('PRAGMA user_version').fetchone()[0] == 32
        columns = {r[1] for r in connection.execute('PRAGMA table_info(metadata_facts)')}
        assert {'entity_kind', 'entity_key', 'field', 'value', 'provider', 'provider_id', 'level', 'status', 'evidence',
                'source_url', 'retrieved_at'} <= columns
    finally:
        connection.close()


def test_the_step_is_idempotent(tmp_path):
    path = tmp_path / 'twice.sqlite3'
    build_v031(path)
    connection = sqlite3.connect(str(path), isolation_level=None)
    try:
        for step in MIGRATIONS[27:]:
            step(connection)
            step(connection)
    finally:
        connection.close()
    Database(path).initialize()
    Database(path).initialize()


def test_a_newer_database_is_still_refused(tmp_path):
    import pytest
    path = tmp_path / 'new.sqlite3'
    Database(path).initialize()
    connection = sqlite3.connect(str(path), isolation_level=None)
    connection.execute('PRAGMA user_version=33')
    connection.close()
    with pytest.raises(sqlite3.DatabaseError):
        Database(path).initialize()


def test_migration_29_adds_the_image_rejection_log(tmp_path):
    path = tmp_path / 'old.sqlite3'
    build_v031(path)
    Database(path).initialize()
    connection = sqlite3.connect(str(path))
    try:
        columns = {r[1] for r in connection.execute('PRAGMA table_info(artwork_rejections)')}
        assert {'kind', 'key', 'action', 'ref', 'image_sha256', 'locator', 'provider', 'note', 'at'} <= columns
        connection.execute("INSERT INTO artwork_rejections(kind,key,action,at) VALUES('artist','k','reject',1)")
        try:
            connection.execute("INSERT INTO artwork_rejections(kind,key,action,at) VALUES('artist','k','delete',1)")
            raise AssertionError('an unknown action must be refused')
        except sqlite3.IntegrityError:
            pass
    finally:
        connection.close()


# ── upgrades from 27 and 28 keep every earlier record ───────────────────────────

def build_at(path, version):
    connection = sqlite3.connect(str(path), isolation_level=None)
    connection.row_factory = sqlite3.Row
    for step in MIGRATIONS[:version]:
        step(connection)
    connection.execute(f'PRAGMA user_version={version}')
    return connection


def populate(connection):
    """Records every earlier version holds: a move and its journal, decisions, a cached answer, a link and a manual identity."""
    connection.execute("INSERT INTO tracks(path,size,extension,mtime_ns,title,artist,album,year,status) "
                       "VALUES('D:/Org/Artist/Album/1.mp3',1,'.mp3',1,'Song','Artist','Album','2001','tagged')")
    connection.execute("INSERT INTO match_results(path,file_size,file_mtime_ns,status,data,created_at,decision) "
                       "VALUES('D:/Org/Artist/Album/1.mp3',1,1,'review','{\"candidates\": []}',5,'accepted')")
    connection.execute("INSERT INTO remote_cache VALUES('musicbrainz:v1:r','{}',5)")
    connection.execute("INSERT INTO manual_identities(path,size,mtime_ns,title,artist,album,created_at) "
                       "VALUES('D:/Org/Artist/Album/1.mp3',1,1,'Mine','Artist','Album',5)")
    connection.execute("INSERT INTO artist_links(credit_key,credit,mb_artist_id,mb_name,status,provenance,reason,looked_up_at) "
                       "VALUES('artist','Artist','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','Artist','linked','musicbrainz','',1)")
    connection.execute("INSERT INTO artwork_decisions(kind,key,action,source,at) VALUES('artist','k','set','user',1)")
    connection.execute("INSERT INTO organize_runs(id,source_root,dest_root,state,created_at,updated_at) VALUES('run1','C:/Music','D:/Org','completed',1,1)")


TABLES = ('tracks', 'match_results', 'remote_cache', 'manual_identities', 'artist_links', 'artwork_decisions', 'organize_runs')


def table_rows(path):
    connection = sqlite3.connect(str(path))
    try:
        return {t: [tuple(r)[:7] if t == 'manual_identities' else tuple(r)
                    for r in connection.execute(f'SELECT * FROM {t} ORDER BY 1')] for t in TABLES}
    finally:
        connection.close()


@pytest.mark.parametrize('version', [27, 28])
def test_an_older_library_upgrades_to_29_with_every_record_unchanged(tmp_path, version):
    path = tmp_path / f'v{version}.sqlite3'
    connection = build_at(path, version)
    populate(connection)
    if version >= 28:
        connection.execute("INSERT INTO metadata_facts(entity_kind,entity_key,field,value,provider,level,status,retrieved_at) "
                           "VALUES('track','D:/Org/Artist/Album/1.mp3','tracknumber','3','musicbrainz',3,'current',1)")
    connection.close()
    before = table_rows(path)
    Database(path).initialize()
    assert table_rows(path) == before
    connection = sqlite3.connect(str(path))
    try:
        assert connection.execute('PRAGMA user_version').fetchone()[0] == SCHEMA_VERSION == 32
        assert connection.execute('SELECT COUNT(*) FROM artwork_rejections').fetchone()[0] == 0
        assert connection.execute('SELECT COUNT(*) FROM metadata_facts').fetchone()[0] == (1 if version >= 28 else 0)
    finally:
        connection.close()
    Database(path).initialize()                                  # and a second start changes nothing
    assert table_rows(path) == before


def test_the_upgrade_runs_in_one_transaction_so_a_failure_leaves_the_library_as_it_was(tmp_path, monkeypatch):
    path = tmp_path / 'v27.sqlite3'
    connection = build_at(path, 27)
    populate(connection)
    connection.close()
    before = table_rows(path)
    from meloshelf.infrastructure import database as module
    broken = list(module.MIGRATIONS[:-1]) + [lambda c: (_ for _ in ()).throw(sqlite3.OperationalError('disk full'))]
    monkeypatch.setattr(module, 'MIGRATIONS', tuple(broken))
    monkeypatch.setattr(module, 'SCHEMA_VERSION', len(broken))
    with pytest.raises(sqlite3.OperationalError):
        Database(path).initialize()
    connection = sqlite3.connect(str(path))
    try:
        assert connection.execute('PRAGMA user_version').fetchone()[0] == 27
    finally:
        connection.close()
    assert table_rows(path) == before
