"""Bounded, read-only library diagnostics and explicit one-file reindex repair."""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from dataclasses import asdict
from pathlib import Path

from meloshelf.application.scanner import LibraryScanner
from meloshelf.infrastructure.fact_store import FactStore
from meloshelf.infrastructure.file_identity import FileRegistry
from meloshelf.infrastructure.repository import LibraryRepository


class HealthError(ValueError):
    pass


ISSUE_LIMIT = 500
log = logging.getLogger(__name__)


class LibraryHealth:
    def __init__(self, database, *, scanner=None):
        self.database = database
        self.scanner = scanner or LibraryScanner()
        self.repo = LibraryRepository(database)
        self.registry = FileRegistry(database)
        self._lock = threading.RLock()
        self._pause = threading.Event()
        self._cancel = threading.Event()
        self._state = 'idle'
        self._checked = 0
        self._total = 0
        self._counts = {}
        self._issues = []
        self._last_completed = None
        self._error = ''

    def start(self, root: str = '', *, deep: bool = False) -> dict:
        if not isinstance(root, str) or (root and not Path(root).is_dir()):
            raise HealthError('Choose an existing source folder')
        with self._lock:
            if self._state in ('running', 'paused'):
                raise HealthError('A library check is already in progress')
            self._pause.clear()
            self._cancel.clear()
            self._state = 'running'
            self._checked = 0
            self._total = 0
            self._counts = {}
            self._issues = []
            self._error = ''
        thread = threading.Thread(target=self._run, args=(root, deep), daemon=True, name='library-health')
        thread.start()
        return self.status()

    def control(self, action: str) -> dict:
        if action == 'pause':
            self._pause.set()
        elif action == 'resume':
            self._pause.clear()
        elif action == 'cancel':
            self._cancel.set()
            self._pause.clear()
        else:
            raise HealthError('Unknown check action')
        return self.status()

    def status(self) -> dict:
        with self._lock:
            return {'state': self._state, 'checked': self._checked, 'total': self._total,
                    'counts': dict(self._counts), 'issues': list(self._issues),
                    'last_completed': self._last_completed, 'error': self._error}

    def _issue(self, kind: str, row: dict, reason: str, action: str = '') -> None:
        with self._lock:
            self._counts[kind] = self._counts.get(kind, 0) + 1
            if len(self._issues) < ISSUE_LIMIT:
                self._issues.append({'kind': kind, 'path': row['path'], 'title': row.get('title') or '',
                                     'artist': row.get('artist') or '', 'album': row.get('album') or '',
                                     'last_seen': row.get('last_seen'), 'reason': reason, 'action': action})

    def _run(self, root: str, deep: bool) -> None:
        try:
            with self.database.read() as db:
                tracks = [dict(row) for row in db.execute('SELECT * FROM tracks ORDER BY path')]
                instances = {row['path']: dict(row) for row in db.execute(
                    "SELECT * FROM file_instances WHERE state='present'")}
                stale = {row[0] for row in db.execute("""SELECT DISTINCT entity_key FROM metadata_facts
                    WHERE entity_kind='track' AND status='suggested'""")}
                conflicts = {row[0] for row in db.execute("""SELECT DISTINCT entity_key FROM metadata_facts
                    WHERE entity_kind='track' AND status='conflict'""")}
                orphans = [row[0] for row in db.execute("""SELECT DISTINCT entity_key FROM metadata_facts
                    WHERE entity_kind='track' AND entity_key NOT IN (SELECT path FROM tracks)""")]
                duplicate_paths = [row[0] for row in db.execute("""SELECT path FROM file_instances
                    WHERE state='present' GROUP BY path HAVING COUNT(*)>1""")]
            with self._lock:
                self._total = len(tracks)
            indexed = {row['path'] for row in tracks}
            for row in tracks:
                if self._cancel.is_set():
                    with self._lock: self._state = 'cancelled'
                    return
                while self._pause.is_set() and not self._cancel.is_set():
                    with self._lock: self._state = 'paused'
                    time.sleep(0.05)
                with self._lock: self._state = 'running'
                path = row['path']
                row['last_seen'] = (instances.get(path) or {}).get('last_seen')
                try:
                    stat = os.stat(path)
                except FileNotFoundError:
                    self._issue('missing', row, 'File is no longer at its saved location.')
                except OSError:
                    self._issue('unreadable', row, 'The file cannot be opened.')
                else:
                    instance = instances.get(path)
                    replaced = bool(instance and instance['os_identity'] and stat.st_ino and
                                    instance['os_identity'] != f'{stat.st_dev}:{stat.st_ino}')
                    if replaced or (stat.st_size, stat.st_mtime_ns) != (row['size'], row['mtime_ns']):
                        same = (instance and instance['size'] == stat.st_size and instance['fingerprint']
                                and not replaced and self.registry._fingerprint(path, stat.st_size) == instance['fingerprint'])
                        reason = ('File bytes match the registered instance; metadata or timestamp changed.' if same
                                  else 'File evidence changed; it may be modified or replaced. Recheck before using old decisions.')
                        self._issue('changed', row, reason, 'reindex')
                    if deep:
                        from meloshelf.infrastructure.tags import read_tags_or_none
                        if read_tags_or_none(Path(path)) is None:
                            self._issue('unreadable_audio', row, 'The audio decoder could not open this file.')
                if not row['title'] or not row['artist'] or not row['album']:
                    self._issue('missing_tags', row, 'Title, artist or album tag is missing.')
                if any(value is not None and (value < 1 or value > 9999)
                       for value in (row['track_no'], row['disc_no'])):
                    self._issue('invalid_numbers', row, 'Track or disc number needs review.')
                if path in stale:
                    self._issue('stale_facts', row, 'Some metadata needs rechecking.')
                if path in conflicts:
                    self._issue('conflicting_metadata', row, 'Stored metadata evidence disagrees.')
                with self._lock: self._checked += 1
            if root:
                for path, _ in self.scanner.iter_files(Path(root), should_stop=self._cancel.is_set):
                    if str(path) not in indexed:
                        self._issue('unindexed', {'path': str(path)}, 'Audio file is not in the library index.')
            for path in orphans:
                self._issue('orphaned_facts', {'path': path}, 'Metadata belongs to a path no longer in the index.')
            for path in duplicate_paths:
                self._issue('conflicting_paths', {'path': path}, 'More than one active file instance claims this path.')
            with self._lock:
                self._state = 'cancelled' if self._cancel.is_set() else 'completed'
                if self._state == 'completed': self._last_completed = time.time()
        except Exception:
            log.exception('library health check failed')
            with self._lock:
                self._state = 'failed'
                self._error = 'The library check could not finish. Try again.'

    def preview_reindex(self, path: str) -> dict:
        with self.database.read() as db:
            before = db.execute('SELECT * FROM tracks WHERE path=?', (path,)).fetchone()
            instance = db.execute("SELECT os_identity FROM file_instances WHERE path=? AND state='present'", (path,)).fetchone()
            unresolved = db.execute("""SELECT 1 FROM organize_items WHERE
                (state IN ('planned','staged','finalizing') OR (state='failed' AND error IN ('source_not_removed','replacement_required')))
                LIMIT 1""").fetchone()
        if not before:
            raise HealthError('This file is not indexed')
        if unresolved:
            raise HealthError('An organizer journal still needs recovery for this file')
        try:
            stat = os.stat(path)
            after = self.scanner.read_track(Path(path), stat)
            confirmed = os.stat(path)
            if (confirmed.st_size, confirmed.st_mtime_ns) != (stat.st_size, stat.st_mtime_ns):
                raise HealthError('The file changed while it was being read')
        except OSError as exc:
            raise HealthError('The file cannot be read') from exc
        replaced = bool(instance and instance['os_identity'] and stat.st_ino and
                        instance['os_identity'] != f'{stat.st_dev}:{stat.st_ino}')
        if not replaced and (stat.st_size, stat.st_mtime_ns) == (before['size'], before['mtime_ns']):
            raise HealthError('The indexed file has not changed')
        return {'path': path, 'before': dict(before), 'after': asdict(after),
                'reason': 'Reindex this file and invalidate old recording-specific facts; audio bytes stay unchanged.'}

    def apply_reindex(self, path: str, expected_size: int, expected_mtime_ns: int) -> dict:
        preview = self.preview_reindex(path)
        after = preview['after']
        if (after['size'], after['mtime_ns']) != (expected_size, expected_mtime_ns):
            raise HealthError('The file changed since the repair preview')
        stat = os.stat(path)
        if (stat.st_size, stat.st_mtime_ns) != (expected_size, expected_mtime_ns):
            raise HealthError('The file changed since the repair preview')
        from meloshelf.domain.models import Track
        self.repo.save_many([Track(**after)])
        identity = self.registry.reconcile(only=[path])
        from meloshelf.infrastructure.decision_binding import bind_after_scan
        bind_after_scan(self.database)
        facts = FactStore(self.database)
        facts.mark_stale_tracks()
        facts.mark_stale_human_facts()
        with self.database.write() as db:
            db.execute('INSERT INTO health_repairs(path,action,before_json,after_json,at) VALUES(?,?,?,?,?)',
                       (path, 'reindex', json.dumps(preview['before']), json.dumps(after), time.time()))
        return {'reindexed': path, 'file_identity': identity}
