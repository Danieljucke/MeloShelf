"""Versioned local snapshots of library intelligence, without audio or OS secrets."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import time
import zipfile
from contextlib import closing
from pathlib import Path

from meloshelf import __version__
from meloshelf.infrastructure.database import SCHEMA_VERSION

FORMAT = 1
ASSET_DIRS = ('artwork', 'artist-photos', 'album-covers', 'organize-covers')


class BackupError(ValueError):
    pass


def _hash_stream(stream) -> str:
    digest = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b''):
        digest.update(block)
    return digest.hexdigest()


def _hash_file(path: Path) -> str:
    with path.open('rb') as source:
        return _hash_stream(source)


def _inventory(archive: zipfile.ZipFile) -> dict:
    names = archive.namelist()
    if len(names) != len(set(names)) or 'manifest.json' not in names:
        raise BackupError('Duplicate or missing backup entry')
    if len(names) > 100_000 or archive.getinfo('manifest.json').file_size > 4_000_000:
        raise BackupError('Backup inventory is too large')
    if any(name.startswith('/') or '\\' in name or ':' in name or '..' in Path(name).parts
           or Path(name).is_absolute() or Path(name).drive for name in names):
        raise BackupError('Unsafe backup entry')
    manifest = json.loads(archive.read('manifest.json'))
    if manifest.get('format') != FORMAT or not isinstance(manifest.get('files'), dict):
        raise BackupError('Unsupported backup format')
    files = manifest['files']
    if set(files) != set(names) - {'manifest.json'} or 'library.sqlite3' not in files:
        raise BackupError('Incomplete backup inventory')
    for name, expected in files.items():
        with archive.open(name) as member:
            if expected != _hash_stream(member):
                raise BackupError(f'Backup checksum mismatch: {name}')
    return manifest


def validate_backup(path: str | Path) -> dict:
    try:
        with zipfile.ZipFile(path) as archive:
            manifest = _inventory(archive)
            with tempfile.TemporaryDirectory() as folder:
                db_path = Path(folder) / 'library.sqlite3'
                with archive.open('library.sqlite3') as member, db_path.open('wb') as output:
                    shutil.copyfileobj(member, output)
                with closing(sqlite3.connect(db_path)) as db:
                    schema = db.execute('PRAGMA user_version').fetchone()[0]
                    if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                        raise BackupError('Backup database failed integrity check')
                    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tracks'").fetchone() is None:
                        raise BackupError('Backup does not contain a MeloShelf library')
                if schema > SCHEMA_VERSION:
                    raise BackupError('Backup requires a newer MeloShelf')
                if schema != manifest.get('schema'):
                    raise BackupError('Backup schema does not match manifest')
        return manifest
    except (OSError, zipfile.BadZipFile, KeyError, json.JSONDecodeError, sqlite3.DatabaseError) as exc:
        raise BackupError('Invalid or damaged backup') from exc


def create_backup(database, destination: str | Path) -> dict:
    """SQLite online backup, then atomic archive publication. Existing backups are never replaced."""
    target = Path(destination).expanduser().resolve()
    if target.exists():
        raise BackupError('A backup with this name already exists')
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        snapshot = Path(folder) / 'library.sqlite3'
        with database.read() as source, closing(sqlite3.connect(snapshot)) as output:
            source.backup(output)
        files = {'library.sqlite3': snapshot}
        for dirname in ASSET_DIRS:
            root = database.path.parent / dirname
            if not root.is_dir():
                continue
            for path in root.rglob('*'):
                if path.is_symlink():
                    raise BackupError('Artwork symlinks cannot be backed up')
                if path.is_file():
                    files[f'{dirname}/{path.relative_to(root).as_posix()}'] = path
        with closing(sqlite3.connect(snapshot)) as db:
            schema = db.execute('PRAGMA user_version').fetchone()[0]
            if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise BackupError('Database snapshot failed integrity check')
        manifest = {'format': FORMAT, 'app_version': __version__, 'schema': schema,
                    'created_at': time.time(), 'artwork_files': len(files)-1,
                    'files': {name: _hash_file(path) for name, path in files.items()}}
        archive_path = Path(folder) / 'backup.zip'
        with zipfile.ZipFile(archive_path, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            for name, path in files.items():
                archive.write(path, name)
            archive.writestr('manifest.json', json.dumps(manifest, sort_keys=True))
        validate_backup(archive_path)
        # Hard-link publication refuses a race with another writer and never overwrites an older backup.
        try:
            os.link(archive_path, target)
        except FileExistsError as exc:
            raise BackupError('A backup with this name already exists') from exc
        except OSError:
            # Some removable filesystems cannot create hard links. On Windows a same-volume
            # rename refuses an existing destination and still publishes the finished file atomically.
            if target.exists():
                raise BackupError('A backup with this name already exists')
            os.rename(archive_path, target)
    return manifest


def restore_isolated(archive_path: str | Path, destination: str | Path) -> dict:
    """Create a new profile only; never replace an active or existing profile."""
    target = Path(destination).expanduser().resolve()
    if target.exists():
        raise BackupError('Restore destination already exists')
    manifest = validate_backup(archive_path)
    target.mkdir(parents=True)
    try:
        with zipfile.ZipFile(archive_path) as archive:
            for name in manifest['files']:
                path = target / name
                path.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(name) as member, path.open('wb') as output:
                    shutil.copyfileobj(member, output)
                if _hash_file(path) != manifest['files'][name]:
                    raise BackupError(f'Backup checksum mismatch: {name}')
        with closing(sqlite3.connect(target / 'library.sqlite3')) as db:
            if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise BackupError('Restored database failed integrity check')
    except BaseException:
        shutil.rmtree(target)
        raise
    return manifest
