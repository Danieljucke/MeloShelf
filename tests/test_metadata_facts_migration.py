"""Migrations 28 (metadata_facts) and 29 (artwork_rejections) are additive: a v0.3.1 database (schema 27) keeps every row, and running the
step twice changes nothing. The test works on a database built in a temporary folder, never on a real library."""
import sqlite3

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


def test_schema_is_29():
    assert SCHEMA_VERSION == 29


def test_a_v031_database_upgrades_without_losing_rows(tmp_path):
    path = tmp_path / 'old.sqlite3'
    build_v031(path)
    before = counts(path)
    Database(path).initialize()
    assert counts(path) == before
    connection = sqlite3.connect(str(path))
    try:
        assert connection.execute('PRAGMA user_version').fetchone()[0] == 29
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
    connection.execute('PRAGMA user_version=30')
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
