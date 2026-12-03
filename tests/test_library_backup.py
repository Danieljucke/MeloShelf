import sqlite3
import zipfile

import pytest

from meloshelf.application.library_backup import BackupError, create_backup, restore_isolated, validate_backup
from meloshelf.infrastructure.database import Database


def test_wal_backup_restores_data_and_artwork_without_touching_audio(tmp_path):
    profile = tmp_path / 'live'
    profile.mkdir()
    db = Database(profile / 'library.sqlite3')
    db.initialize()
    with db.write() as connection:
        connection.execute("INSERT INTO tracks(path,size,extension,mtime_ns,title,artist,album,year,status) "
                           "VALUES('X:/song.mp3',1,'.mp3',1,'Song','Artist','Album','','tagged')")
        connection.execute("""INSERT INTO manual_identities(path,size,mtime_ns,title,artist,album,created_at)
                              VALUES('X:/song.mp3',1,1,'My Song','My Artist','My Album',1)""")
        connection.execute("""INSERT INTO organize_runs(id,source_root,dest_root,state,created_at,updated_at)
                              VALUES('interrupted','X:/','Y:/','interrupted',1,1)""")
        connection.execute("""INSERT INTO organize_items(run_id,seq,source_path,relative,kind,state)
                              VALUES('interrupted',1,'X:/song.mp3','song.mp3','copy','staged')""")
    image = profile / 'artist-photos' / 'owned.jpg'
    image.parent.mkdir()
    image.write_bytes(b'private image')
    backup = tmp_path / 'backup.zip'
    manifest = create_backup(db, backup)
    assert validate_backup(backup) == manifest
    restored = tmp_path / 'restored'
    restore_isolated(backup, restored)
    with sqlite3.connect(restored / 'library.sqlite3') as connection:
        assert connection.execute('SELECT title FROM tracks').fetchone()[0] == 'Song'
        assert connection.execute('SELECT title FROM manual_identities').fetchone()[0] == 'My Song'
        assert connection.execute('SELECT state FROM organize_items').fetchone()[0] == 'staged'
        assert connection.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert (restored / 'artist-photos' / 'owned.jpg').read_bytes() == b'private image'
    assert not (restored / 'X:' / 'song.mp3').exists()
    with pytest.raises(BackupError):
        restore_isolated(backup, restored)
    with pytest.raises(BackupError):
        create_backup(db, backup)


def test_corrupt_backup_cannot_create_profile(tmp_path):
    archive = tmp_path / 'bad.zip'
    with zipfile.ZipFile(archive, 'w') as out:
        out.writestr('manifest.json', '{"format": 1, "files": {"library.sqlite3": "wrong"}}')
        out.writestr('library.sqlite3', b'bad')
    with pytest.raises(BackupError):
        restore_isolated(archive, tmp_path / 'should-not-exist')
    assert not (tmp_path / 'should-not-exist').exists()


def test_interrupted_archive_write_never_publishes_backup(tmp_path, monkeypatch):
    db = Database(tmp_path / 'library.sqlite3')
    db.initialize()
    target = tmp_path / 'interrupted.zip'
    original = zipfile.ZipFile.writestr

    def fail_manifest(self, name, data, *args, **kwargs):
        if name == 'manifest.json':
            raise OSError('disk stopped')
        return original(self, name, data, *args, **kwargs)

    monkeypatch.setattr(zipfile.ZipFile, 'writestr', fail_manifest)
    with pytest.raises(OSError):
        create_backup(db, target)
    assert not target.exists()


def test_future_schema_backup_is_refused(tmp_path):
    db = Database(tmp_path / 'library.sqlite3')
    db.initialize()
    with sqlite3.connect(db.path) as connection:
        connection.execute('PRAGMA user_version=999')
    target = tmp_path / 'future.zip'
    with pytest.raises(BackupError, match='newer'):
        create_backup(db, target)
    assert not target.exists()
