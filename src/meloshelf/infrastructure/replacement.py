"""Replacement transitions within the existing organizer item journal."""
import json
import os
from pathlib import Path

PREFIX = 'duplicate_replacement:'


def payload(row):
    reason = row.get('reason', '')
    return json.loads(reason[len(PREFIX):]) if reason.startswith(PREFIX) else None


def publish(source, target):
    """Publish without replacing a concurrently created file on either supported platform."""
    if os.name == 'nt':
        os.rename(source, target)  # Windows rename refuses an occupied target.
    else:
        os.link(source, target)
        if not os.path.samefile(source,target):
            raise OSError('Publication source identity changed')
        os.unlink(source)


def execute(engine, run_id, dest, row):
    from meloshelf.infrastructure.organizer import file_sha256, copy_stream
    from meloshelf.infrastructure.path_registry import rekey_path
    data = payload(row)
    seq = row['seq']
    source = Path(row['source_path'])
    old = Path(data['path'])
    final = engine._final_for(dest, row['relative'])
    recovery = dest.parent / ('.' + dest.name + '-meloshelf-recovery') / run_id / str(seq)
    backup = recovery / old.name
    temp = final.with_name(f'.meloshelf-replacement-{run_id}-{seq}{final.suffix}')
    verified_snapshots={}

    def update(phase, state, **fields):
        data['phase'] = phase
        engine._set_item(run_id, seq, reason=PREFIX + json.dumps(data), state=state, **fields)

    def verified(path, digest):
        if not path.is_file() or path.is_symlink():
            return False
        before=path.stat()
        if file_sha256(path)!=digest:
            return False
        after=path.stat()
        if (before.st_dev,before.st_ino,before.st_ctime_ns,before.st_mtime_ns,before.st_size)!=(after.st_dev,after.st_ino,after.st_ctime_ns,after.st_mtime_ns,after.st_size):
            return False
        verified_snapshots[str(path)]=[after.st_dev,after.st_ino,after.st_ctime_ns,after.st_mtime_ns,after.st_size]
        return True

    def same_identity(path, expected):
        if not expected:
            return True
        stat=path.stat()
        return [stat.st_dev,stat.st_ino,stat.st_ctime_ns,stat.st_mtime_ns,stat.st_size] == expected

    if not old.resolve().is_relative_to(dest.resolve()) or not final.resolve().is_relative_to(dest.resolve()):
        raise OSError('Replacement path escapes its destination')
    recovery_root=dest.parent / ('.' + dest.name + '-meloshelf-recovery')
    if not recovery.resolve().is_relative_to(recovery_root.absolute()) or backup.is_symlink():
        raise OSError('Recovery storage must not follow symlinks')
    phase = data.get('phase', 'planned')
    if phase in ('planned', 'staging'):
        if (not verified(source, data['source_sha256']) or not verified(old, data['sha256']) or
                not same_identity(source,data.get('source_identity')) or not same_identity(old,data.get('existing_identity'))):
            raise OSError('Replacement input changed since confirmation')
        final.parent.mkdir(parents=True, exist_ok=True)
        recovery.mkdir(parents=True, exist_ok=True)
        engine.check_room(str(dest), source.stat().st_size)
        update('staging', 'staged', source_sha=data['source_sha256'])
        engine._hook('replacement_before_stage', source=str(source), final=str(final))
        if temp.exists() and not verified(temp, data['source_sha256']):
            temp.unlink()  # Only this journal item's private, incomplete staging file.
        if not temp.exists():
            with source.open('rb') as reader, temp.open('xb') as writer:
                copy_stream(reader, writer)
                writer.flush()
                os.fsync(writer.fileno())
        engine._hook('replacement_after_copy', source=str(source), temp=str(temp))
        if not verified(temp, data['source_sha256']) or not verified(source, data['source_sha256']):
            raise OSError('Staged replacement failed verification')
        update('staged', 'staged')
        engine._hook('replacement_after_stage', source=str(source), temp=str(temp))
        phase = 'staged'

    if phase == 'staged':
        if not verified(temp, data['source_sha256']) or not verified(source, data['source_sha256']):
            raise OSError('Replacement source or stage changed')
        if not backup.exists():
            if not verified(old, data['sha256']) or not same_identity(old,data.get('existing_identity')):
                raise OSError('Existing destination changed')
            engine._hook('replacement_before_backup', source=str(source), existing=str(old))
            publish(old, backup)
        elif old.exists():
            # A crash between link and unlink on POSIX may leave the same physical file at both paths.
            if os.path.samefile(old, backup) and verified(old, data['sha256']):
                old.unlink()
            else:
                raise OSError('Existing destination was recreated; refusing to remove it')
        if not verified(backup, data['sha256']):
            raise OSError('Recovery copy failed verification')
        engine._hook('replacement_after_backup', source=str(source), backup=str(backup))
        update('backed_up', 'finalizing', final_sha=data['source_sha256'], final_size=temp.stat().st_size)
        phase = 'backed_up'

    if not verified(backup, data['sha256']):
        raise OSError('Recovery copy is missing or changed')
    if phase == 'backed_up':
        stat = backup.stat()
        rekey_path(engine.database, str(old), str(backup), size=stat.st_size, mtime_ns=stat.st_mtime_ns)
        update('old_rekeyed', 'finalizing')
        engine._hook('replacement_after_backup_database', backup=str(backup))
        phase = 'old_rekeyed'
    if phase == 'old_rekeyed':
        engine._hook('replacement_before_publish', source=str(source), final=str(final))
        if not final.exists():
            if not verified(temp, data['source_sha256']):
                raise OSError('Verified stage is missing')
            publish(temp, final)
        elif not verified(final, data['source_sha256']):
            raise OSError('Replacement target is occupied by another file')
        if not verified(final, data['source_sha256']):
            raise OSError('Published replacement failed verification')
        update('published', 'finalizing')
        engine._hook('replacement_after_publish', source=str(source), final=str(final))
    row = engine._row(run_id, seq)
    if not verified(final, data['source_sha256']):
        raise OSError('Published replacement changed; source is retained')
    engine._hook('replacement_before_source_removal', source=str(source), final=str(final))
    if source.exists() and not same_identity(source,data.get('source_identity')):
        raise OSError('Source identity changed; source is retained')
    # Metadata and decisions stay attached to their own physical recording. No tags are copied from another edition.
    row['tags'] = {}
    result = engine._complete_move(run_id, dest, row) if engine.mode == 'move' else 0
    if engine.mode != 'move':
        from meloshelf.application.scanner import LibraryScanner
        from meloshelf.infrastructure.repository import LibraryRepository
        LibraryRepository(engine.database).save_many([LibraryScanner().read_track(final, final.stat())])
        engine._set_item(run_id, seq, state='done')
        result = 1
    if temp.exists() and verified(temp, data['source_sha256']):
        temp.unlink()
    if result and engine.mode!='move':
        from meloshelf.application.duplicate_merge import remember_verified_relocation
        remember_verified_relocation(engine.database,final,data['source_sha256'],verified_snapshots[str(final)])
    engine._hook('replacement_after_database', source=str(source), final=str(final))
    return result
