import sqlite3
import zipfile
from pathlib import Path

import pytest

from meloshelf.application.library_backup import (BackupError, create_backup, restore_isolated, validate_backup,
                                                   preview_current_restore, prepare_current_restore, apply_pending_restore)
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


def test_current_profile_restore_stages_checkpoint_and_applies_on_restart(tmp_path):
    source = Database(tmp_path / 'source' / 'library.sqlite3')
    source.initialize()
    with source.write() as db:
        db.execute("INSERT INTO tracks(path,size,extension,mtime_ns,title,artist,album,year,status) "
                   "VALUES('X:/new.mp3',1,'.mp3',1,'New','Artist','Album','','tagged')")
    archive = tmp_path / 'source.zip'
    create_backup(source, archive)
    live = Database(tmp_path / 'live' / 'library.sqlite3')
    live.initialize()
    preview = preview_current_restore(live, archive)
    assert preview['current_tracks'] == 0 and preview['restored_tracks'] == 1
    result = prepare_current_restore(live, archive, preview['archive_sha256'])
    assert result['restart_required'] and validate_backup(result['recovery_backup'])['schema'] == 32
    with live.read() as db:
        assert db.execute('SELECT COUNT(*) FROM tracks').fetchone()[0] == 0
    apply_pending_restore(live.path)
    Database(live.path).initialize()
    with live.read() as db:
        assert db.execute('SELECT title FROM tracks').fetchone()[0] == 'New'
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'


def test_current_restore_rejects_unsafe_journal_and_changed_archive(tmp_path):
    live = Database(tmp_path / 'live' / 'library.sqlite3')
    live.initialize()
    archive = tmp_path / 'source.zip'
    create_backup(live, archive)
    with pytest.raises(BackupError, match='changed'):
        prepare_current_restore(live, archive, 'wrong')
    with live.write() as db:
        db.execute("INSERT INTO organize_runs(id,source_root,dest_root,state,created_at,updated_at) "
                   "VALUES('r','X:/','Y:/','interrupted',1,1)")
        db.execute("INSERT INTO organize_items(run_id,seq,source_path,relative,kind,state) "
                   "VALUES('r',1,'X:/a.mp3','a.mp3','copy','staged')")
    with pytest.raises(BackupError, match='operations'):
        preview_current_restore(live, archive)
    assert not (live.path.parent / '.restore-pending.json').exists()


def test_current_restore_rolls_back_when_swap_fails(tmp_path, monkeypatch):
    import meloshelf.application.library_backup as backup_module
    live = Database(tmp_path / 'live' / 'library.sqlite3')
    live.initialize()
    with live.write() as db:
        db.execute("INSERT INTO tracks(path,size,extension,mtime_ns,title,artist,album,year,status) "
                   "VALUES('X:/old.mp3',1,'.mp3',1,'Old','Artist','Album','','tagged')")
    source = Database(tmp_path / 'source' / 'library.sqlite3')
    source.initialize()
    archive = tmp_path / 'source.zip'
    create_backup(source, archive)
    preview = preview_current_restore(live, archive)
    result = prepare_current_restore(live, archive, preview['archive_sha256'])
    original = backup_module.os.replace
    def fail_staged(source_path, target_path):
        source = Path(source_path)
        if 'restore-' in source.parent.name and not source.parent.name.endswith('-previous') and source.name == 'library.sqlite3':
            raise OSError('disk failed')
        return original(source_path, target_path)
    monkeypatch.setattr(backup_module.os, 'replace', fail_staged)
    with pytest.raises(OSError, match='disk failed'):
        apply_pending_restore(live.path)
    with live.read() as db:
        assert db.execute('SELECT title FROM tracks').fetchone()[0] == 'Old'
    assert validate_backup(result['recovery_backup'])['schema'] == 32
