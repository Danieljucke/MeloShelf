import errno
import hashlib
from pathlib import Path

import pytest

from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.organizer import Organizer, WorkItem


class Crash(BaseException):
    pass


@pytest.fixture
def replacement(tmp_path):
    db = Database(tmp_path / 'profile' / 'library.sqlite3')
    db.initialize()
    source, dest = tmp_path / 'source', tmp_path / 'dest'
    source.mkdir(); dest.mkdir()
    incoming, existing = source / 'incoming.flac', dest / 'old.mp3'
    incoming.write_bytes(b'new selected recording' * 100)
    existing.write_bytes(b'previous destination' * 100)
    old, new = existing.read_bytes(), incoming.read_bytes()
    evidence = {'path': str(existing), 'sha256': hashlib.sha256(old).hexdigest(),
                'source_sha256': hashlib.sha256(new).hexdigest()}
    work = WorkItem(str(incoming), 'ignored.flac', replacement=evidence)
    return db, source, dest, incoming, existing, work, old, new


HOOKS = ['replacement_before_stage', 'replacement_after_copy', 'replacement_after_stage',
         'replacement_before_backup', 'replacement_after_backup', 'replacement_after_backup_database',
         'replacement_before_publish', 'replacement_after_publish', 'replacement_before_source_removal',
         'after_source_removed', 'replacement_after_database']


@pytest.mark.parametrize('point', HOOKS)
def test_restart_recovers_every_replacement_transition(replacement, point):
    db, source, dest, incoming, existing, work, old, new = replacement
    engine = Organizer(db, mode='move', hooks={point: lambda **_: (_ for _ in ()).throw(Crash())})
    run = engine.create_run(str(source), str(dest), [work])
    with pytest.raises(Crash):
        engine.execute(run)
    engine = Organizer(db, mode='move')
    assert engine.execute(run) == 'completed'
    assert engine.execute(run) == 'completed'
    assert (dest / 'old.flac').read_bytes() == new
    backup = dest.parent / '.dest-meloshelf-recovery' / run / '0' / 'old.mp3'
    assert backup.read_bytes() == old
    assert not incoming.exists()
    with db.read() as connection:
        assert connection.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'


@pytest.mark.parametrize('error', [PermissionError('locked'), OSError(errno.ENOSPC, 'disk full'),
                                OSError(errno.ENODEV, 'disconnected')])
def test_io_failure_retains_source_and_old_destination_until_recovered(replacement, error):
    db, source, dest, incoming, existing, work, old, new = replacement
    engine = Organizer(db, mode='move', hooks={'replacement_before_backup': lambda **_: (_ for _ in ()).throw(error)})
    run = engine.create_run(str(source), str(dest), [work])
    assert engine.execute(run) == 'failed'
    assert incoming.read_bytes() == new and existing.read_bytes() == old
    assert Organizer(db, mode='move').execute(run) == 'completed'


def test_stale_destination_is_never_overwritten(replacement):
    db, source, dest, incoming, existing, work, old, new = replacement
    engine = Organizer(db, mode='move')
    run = engine.create_run(str(source), str(dest), [work])
    existing.write_bytes(b'unrelated music')
    assert engine.execute(run) == 'failed'
    assert existing.read_bytes() == b'unrelated music' and incoming.read_bytes() == new


def test_partial_copy_disk_full_is_retried_without_losing_either_original(replacement,monkeypatch):
    import meloshelf.infrastructure.organizer as module
    db,source,dest,incoming,existing,work,old,new=replacement
    original=module.copy_stream
    def partial(reader,writer):
        writer.write(reader.read(10))
        raise OSError(errno.ENOSPC,'disk full while copying')
    monkeypatch.setattr(module,'copy_stream',partial)
    engine=Organizer(db,mode='move');run=engine.create_run(str(source),str(dest),[work])
    assert engine.execute(run)=='failed'
    assert incoming.read_bytes()==new and existing.read_bytes()==old
    monkeypatch.setattr(module,'copy_stream',original)
    assert engine.execute(run)=='completed'


@pytest.mark.parametrize('fail_after_commit',[False,True])
def test_replacement_preserves_both_instances_and_facts_across_database_failure(replacement,monkeypatch,fail_after_commit):
    import sqlite3
    import meloshelf.infrastructure.path_registry as registry
    from meloshelf.domain.models import Track
    from meloshelf.infrastructure.repository import LibraryRepository
    from meloshelf.infrastructure.file_identity import FileRegistry
    db,source,dest,incoming,existing,work,old,new=replacement
    for path,title in [(incoming,'Selected'),(existing,'Previous')]:
        stat=path.stat()
        LibraryRepository(db).save_many([Track(str(path),stat.st_size,path.suffix,stat.st_mtime_ns,title,'Artist','Album','','tagged')])
        with db.write() as connection:
            connection.execute("INSERT INTO metadata_facts(entity_kind,entity_key,field,value,provider,level,status,retrieved_at) VALUES('track',?,'title',?,'human',4,'current',1)",(str(path),title))
    FileRegistry(db).reconcile()
    with db.write() as connection:
        connection.execute("INSERT INTO file_instances(instance_id,path,size,mtime_ns,state,first_seen,last_seen) VALUES('historical',?,1,1,'superseded',0,0)",(str(incoming),))
    with db.read() as connection:
        identities={row['path']:row['instance_id'] for row in connection.execute("SELECT * FROM file_instances WHERE state='present'")}
    original=registry.rekey_path
    def fail_new(database,old_path,*args,**kwargs):
        if old_path==str(incoming):
            if fail_after_commit:
                original(database,old_path,*args,**kwargs)
            raise sqlite3.OperationalError('database temporarily locked')
        return original(database,old_path,*args,**kwargs)
    monkeypatch.setattr(registry,'rekey_path',fail_new)
    engine=Organizer(db,mode='move');run=engine.create_run(str(source),str(dest),[work])
    with pytest.raises(sqlite3.OperationalError):engine.execute(run)
    assert (dest/'old.flac').read_bytes()==new
    monkeypatch.setattr(registry,'rekey_path',original)
    assert engine.execute(run)=='completed'
    assert engine.execute(run)=='completed'
    backup=dest.parent/'.dest-meloshelf-recovery'/run/'0'/'old.mp3'
    with db.read() as connection:
        assert connection.execute("SELECT instance_id FROM file_instances WHERE path=? AND state='present'",(str(backup),)).fetchone()[0]==identities[str(existing)]
        assert connection.execute("SELECT instance_id FROM file_instances WHERE path=? AND state='present'",(str(dest/'old.flac'),)).fetchone()[0]==identities[str(incoming)]
        facts=dict(connection.execute("SELECT entity_key,value FROM metadata_facts WHERE field='title'"))
        assert facts[str(backup)]=='Previous' and facts[str(dest/'old.flac')]=='Selected'
    assert FileRegistry(db).reconcile()['changed']==0


def test_failed_replacement_blocks_profile_restore(replacement):
    from meloshelf.application.library_backup import create_backup,preview_current_restore,BackupError
    db,source,dest,incoming,existing,work,old,new=replacement
    archive=source.parent/'before.zip';create_backup(db,archive)
    engine=Organizer(db,mode='move',hooks={'replacement_before_backup':lambda **_:(_ for _ in ()).throw(PermissionError('locked'))})
    run=engine.create_run(str(source),str(dest),[work]);assert engine.execute(run)=='failed'
    with pytest.raises(BackupError,match='operations'):preview_current_restore(db,archive)


def test_replacement_target_collision_is_refused_before_any_move(replacement):
    from meloshelf.infrastructure.organizer import DestinationError
    db,source,dest,incoming,existing,work,old,new=replacement
    unrelated=source/'another.flac';unrelated.write_bytes(b'unrelated audio')
    with pytest.raises(DestinationError,match='collides'):
        Organizer(db,mode='move').create_run(str(source),str(dest),[work,WorkItem(str(unrelated),'OLD.flac')])
    assert incoming.read_bytes()==new and existing.read_bytes()==old and unrelated.read_bytes()==b'unrelated audio'
