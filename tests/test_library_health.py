import time
import os

import pytest

from meloshelf.application.library_health import HealthError, LibraryHealth
from meloshelf.application.scanner import LibraryScanner
from meloshelf.domain.models import Track
from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.repository import LibraryRepository
from meloshelf.infrastructure.file_identity import FileRegistry


def finish(service):
    until = time.monotonic() + 5
    while service.status()['state'] in ('running', 'paused') and time.monotonic() < until:
        time.sleep(.01)
    assert service.status()['state'] == 'completed'
    return service.status()


def test_health_reports_real_missing_changed_and_unindexed_files(tmp_path):
    folder = tmp_path / 'music'
    folder.mkdir()
    valid = folder / 'valid.mp3'
    changed = folder / 'changed.mp3'
    new = folder / 'new.mp3'
    for path in (valid, changed, new):
        path.write_bytes(b'first audio')
    db = Database(tmp_path / 'library.sqlite3')
    db.initialize()
    repo = LibraryRepository(db)
    missing = folder / 'missing.mp3'
    rows = []
    for path in (valid, changed, missing):
        stat = valid.stat()
        rows.append(Track(str(path), stat.st_size, '.mp3', stat.st_mtime_ns,
                          path.stem, 'Artist', 'Album', '', 'tagged'))
    repo.save_many(rows)
    changed.write_bytes(b'changed audio with different length')
    service = LibraryHealth(db, scanner=LibraryScanner(lambda path: {'title': path.stem,
                                                                       'artist': 'Artist', 'album': 'Album'}))
    service.start(str(folder))
    result = finish(service)
    assert result['counts'] == {'changed': 1, 'missing': 1, 'unindexed': 1}
    assert result['checked'] == 3 and result['last_completed']
    assert {issue['path'] for issue in result['issues']} == {str(changed), str(missing), str(new)}
    assert repo.count_tracks() == 3  # diagnostics preserve records


def test_health_detects_recreated_file_with_preserved_size_and_mtime(tmp_path):
    path = tmp_path / 'song.mp3'
    path.write_bytes(b'first')
    db = Database(tmp_path / 'library.sqlite3')
    db.initialize()
    before = path.stat()
    LibraryRepository(db).save_many([Track(str(path), before.st_size, '.mp3', before.st_mtime_ns,
                                           'Old', 'Artist', 'Album', '', 'tagged')])
    FileRegistry(db).reconcile()
    path.unlink()
    path.write_bytes(b'other')
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    service = LibraryHealth(db, scanner=LibraryScanner(lambda _: {'title': 'New', 'artist': 'Artist', 'album': 'Album'}))
    service.start()
    assert finish(service)['counts']['changed'] == 1
    preview = service.preview_reindex(str(path))
    service.apply_reindex(str(path), preview['after']['size'], preview['after']['mtime_ns'])
    with db.read() as connection:
        assert connection.execute('SELECT title FROM tracks').fetchone()[0] == 'New'


def test_health_repair_reindexes_one_file_and_refuses_active_journal(tmp_path):
    path = tmp_path / 'song.mp3'
    path.write_bytes(b'old bytes')
    db = Database(tmp_path / 'library.sqlite3')
    db.initialize()
    before = path.stat()
    LibraryRepository(db).save_many([Track(str(path), before.st_size, '.mp3', before.st_mtime_ns,
                                           'Old', 'Artist', 'Album', '', 'tagged')])
    path.write_bytes(b'new and longer bytes')
    service = LibraryHealth(db, scanner=LibraryScanner(lambda _: {'title': 'New', 'artist': 'Artist', 'album': 'Album'}))
    preview = service.preview_reindex(str(path))
    assert preview['before']['title'] == 'Old' and preview['after']['title'] == 'New'
    with pytest.raises(HealthError):
        service.apply_reindex(str(path), -1, -1)
    service.apply_reindex(str(path), preview['after']['size'], preview['after']['mtime_ns'])
    with db.read() as connection:
        assert connection.execute('SELECT title FROM tracks').fetchone()[0] == 'New'
        assert connection.execute('SELECT COUNT(*) FROM health_repairs').fetchone()[0] == 1
    assert path.read_bytes() == b'new and longer bytes'


def test_health_refuses_repair_while_move_journal_is_unresolved(tmp_path):
    path = tmp_path / 'song.mp3'
    path.write_bytes(b'old')
    db = Database(tmp_path / 'library.sqlite3')
    db.initialize()
    stat = path.stat()
    LibraryRepository(db).save_many([Track(str(path), stat.st_size, '.mp3', stat.st_mtime_ns,
                                           'Old', 'Artist', 'Album', '', 'tagged')])
    path.write_bytes(b'new longer')
    with db.write() as connection:
        connection.execute("""INSERT INTO organize_runs(id,source_root,dest_root,state,created_at,updated_at)
                              VALUES('r',?,?,?,1,1)""", (str(tmp_path), str(tmp_path / 'dest'), 'running'))
        connection.execute("""INSERT INTO organize_items(run_id,seq,source_path,relative,kind,state)
                              VALUES('r',1,?,'song.mp3','copy','staged')""", (str(path),))
    health = LibraryHealth(db, scanner=LibraryScanner(lambda _: {'title': 'New'}))
    with pytest.raises(HealthError, match='journal'):
        health.preview_reindex(str(path))
