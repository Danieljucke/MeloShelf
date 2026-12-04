"""The organizing workflow: scan, recognise what needs it, plan, find covers, MOVE, report. One action for the person.

Reuses the existing parts: the scanner and its durable jobs, the recognition pipeline and its stored results, and the
journaled move engine. Each phase is honest about itself: a finished scan is not an organized library.
Phases: scanning -> recognizing -> planning -> artwork -> moving -> completed (or completed_with_errors / paused / cancelled /
failed). Everything here is restartable: running the same workflow again resumes whichever part was interrupted.
"""
import dataclasses
import json
import logging
from dataclasses import replace
import os
import threading
import time
import uuid
from pathlib import Path

from meloshelf.domain.artists import canonical_key
from meloshelf.domain.classify import Recognized, decide, enriched_tags, fields_to_write, needs_recognition
from meloshelf.domain.filename_order import OrderHints, recurring_sides
from meloshelf.domain.models import is_unknown_name
from meloshelf.domain.organize import LEGACY_REVIEW_FOLDERS, REVIEW_FOLDER, PlanEntry, canonical_spellings, plan_destinations, safe_component
from meloshelf.infrastructure.match_store import MatchStore
from meloshelf.infrastructure.name_lessons import NameLessons, folder_key
from meloshelf.infrastructure.organizer import DestinationError, Organizer, WorkItem, check_destination, file_sha256
from meloshelf.infrastructure.path_registry import json_setting_names_under, legacy_records_under, rekey_folder, rekey_json_setting
from meloshelf.infrastructure.repository import LibraryRepository
from meloshelf.infrastructure.fact_store import FactStore
from meloshelf.infrastructure.tag_writer import restore_tags
from meloshelf.infrastructure.tags import read_tags, read_tags_or_none

log = logging.getLogger(__name__)
SETTING = 'organize_workflow'
DISMISSED_SETTING = 'review_dismissed'      # full paths of review songs the person chose to leave as they are
TERMINAL = ('completed', 'completed_with_errors', 'failed', 'cancelled', 'paused', 'interrupted', 'idle')
APPROVED = ('AUTO_APPROVED', 'USER_APPROVED')
RUNNING_PHASES = ('scanning', 'recognizing', 'planning', 'artwork', 'moving')
RESTORED_FIELDS = ('title', 'artist', 'album')


class OrganizeBusy(Exception):
    """Something is already moving or scanning files; nothing else may change them at the same time."""


class ReviewFolderLocked(Exception):
    """The review folder still has its old name and the system will not rename it now; nothing may move into it yet."""


class UnknownReviewBatch(Exception):
    """No saved review batch has this id."""


def _restore_for_undo(path: str, tags: dict, cover: str = '') -> bool:
    """The undo's tagger, run by the engine on the verified copy only. A failure raises OSError, which makes the engine
    drop the copy and leave the organized original exactly where it is."""
    try:
        restored = restore_tags(path, tags)
    except Exception as exc:
        raise OSError(f'tags could not be restored ({type(exc).__name__})') from exc
    if not restored:
        raise OSError('tags could not be restored')
    return True


def _baseline(path: str) -> dict | None:
    """The file's title, artist and album before a save touches it; None when the file cannot be read (unknown, not empty)."""
    tags = read_tags_or_none(Path(path))
    return None if tags is None else {k: v for k, v in tags.items() if k in RESTORED_FIELDS}


def _never_same_volume(source: str, folder: str) -> bool:
    """Undo copies and verifies instead of renaming, so the original is never the copy that gets its tags rewritten."""
    return False


def _batch_key(batch_id: str) -> str:
    return f'review_batch:{batch_id}'


def _inside(path: str, folder: str) -> bool:
    return os.path.normcase(os.path.abspath(path)).startswith(os.path.normcase(os.path.abspath(folder)) + os.sep)


def _renamed_review_path(path: str, root: str) -> str:
    """A review path recorded under a legacy folder name, spelled under the current review folder."""
    for name in LEGACY_REVIEW_FOLDERS:
        legacy = os.path.join(root, name)
        if _inside(path, legacy):
            return os.path.join(root, REVIEW_FOLDER, os.path.relpath(path, legacy))
    return path


def normalize_folder(path: str) -> str:
    """The folder spelled the way the scanner stores it (resolved, native separators). A folder picked in a dialog comes
    back with forward slashes; indexed paths do not, so every comparison must use this one spelling."""
    return str(Path(path).expanduser().resolve())


def recognized_from_row(row: dict) -> Recognized | None:
    """What the stored recognition result for a track's current content says; None when there is none."""
    status = row.get('recording_status') or ''
    text = row.get('match_data')
    if not text and not status:
        return None
    data = json.loads(text) if text else {}
    candidates = data.get('candidates') or []
    chosen = row.get('selected_recording_id') or ''
    top = next((c for c in candidates if chosen and c.get('recording_id') == chosen), candidates[0] if candidates else None)
    if status in APPROVED and top:
        releases = tuple(d['title'] for d in (top.get('release_details') or []) if d.get('title')) \
            or tuple(top.get('releases') or ())
        verdict = (top.get('evidence') or {}).get('version_verdict', 'insufficient')
        return Recognized(True, True, top.get('title', ''), top.get('artist', ''), releases, verdict)
    code = 'rejected_by_user' if status == 'REJECTED' else ('weak_evidence' if top else 'not_recognised')
    return Recognized(False, True, (top or {}).get('title', ''), (top or {}).get('artist', ''), reason_code=code)


class OrganizeService:
    def __init__(self, database, jobs, *, tagger=None, free_space=None, clock=time.time, covers=None, hooks=None, mode='move', same_volume=None, metadata=None):
        self.database = database
        self.jobs = jobs
        self.tagger = tagger
        self.free_space = free_space
        self.clock = clock
        self.mode, self.same_volume = mode, same_volume
        self.hooks = hooks                      # test seam: simulated crashes at chosen steps
        self._cover_cache: dict = {}            # (artist, album) -> cover file found during this run
        self.covers = covers                    # optional: cover_for(decision, entries) -> path or ''
        self.metadata = metadata                # optional: metadata(should_cancel, offline) settles release facts before planning
        self.store = MatchStore(database)
        self.repo = LibraryRepository(database)
        self._lock = threading.RLock()
        self._migrate_lock = threading.RLock()  # one review-folder migration at a time
        self._thread: threading.Thread | None = None
        self._control: str | None = None
        self._undoing = False                   # an undo is moving files back: no run may start until it finishes
        self._status = self._load()
        if self._status['phase'] not in TERMINAL:                     # the process that was running it is gone
            self._status['phase'] = 'interrupted'
            self._persist()

    # ── status ───────────────────────────────────────────────────────────────────

    def _load(self) -> dict:
        saved = self.store.get_setting(SETTING, None)
        base = {'phase': 'idle', 'source': '', 'dest': '', 'run_id': '', 'scan_job': '', 'identify_job': '',
                'phases_seen': [], 'summary': {}, 'warnings': [], 'recognition_blocker': '', 'artwork': {}, 'error_code': '',
                'scanned': 0, 'identify': {}, 'empty_reason': '', 'batch': {}, 'started_at': None, 'updated_at': None}
        return {**base, **saved} if isinstance(saved, dict) else base

    def _persist(self) -> None:
        self._status['updated_at'] = self.clock()
        self.store.set_setting(SETTING, self._status)

    def _phase(self, phase: str) -> None:
        with self._lock:
            self._status['phase'] = phase
            if phase not in self._status['phases_seen'] and phase not in TERMINAL:
                self._status['phases_seen'].append(phase)
            self._persist()

    def _organizer(self, *, restore: bool = False) -> Organizer:
        if restore:
            return Organizer(self.database, tagger=_restore_for_undo, free_space=self.free_space, hooks=self.hooks,
                             mode=self.mode, same_volume=_never_same_volume)
        return Organizer(self.database, tagger=self.tagger, free_space=self.free_space, hooks=self.hooks,
                         mode=self.mode, same_volume=self.same_volume)

    def status(self) -> dict:
        with self._lock:
            status = json.loads(json.dumps(self._status))
        status['running'] = bool(self._thread and self._thread.is_alive())
        status['progress'] = self._progress(status)
        return status

    def busy(self) -> bool:
        """True while a scan, an organize run, a review save or an undo is moving or reading files."""
        with self._lock:
            return self._busy_locked()

    def _busy_locked(self) -> bool:
        return bool((self._thread and self._thread.is_alive()) or self._undoing or self._status['phase'] in RUNNING_PHASES)

    def _progress(self, status: dict) -> dict:
        phase = status['phase']
        try:
            if phase == 'artwork':
                return dict(status.get('artwork') or {'done': 0, 'total': 0})
            if phase == 'moving' and status['run_id']:
                counts = self._organizer().counters(status['run_id'])
                return {'done': counts['done'] + counts['skipped'] + counts['failed'], 'total': counts['total']}
            job_id = status['scan_job'] if phase == 'scanning' else status['identify_job'] if phase == 'recognizing' else ''
            if job_id:
                job = self.jobs.store.get(job_id)
                counts = self.jobs.store.counters(job)
                return {'done': counts['total'] - counts['pending'], 'total': counts['total']}
        except Exception:  # progress is informative only; never let it break a status request
            log.debug('progress unavailable', exc_info=True)
        return {'done': 0, 'total': 0}

    # ── reading the library into decisions ───────────────────────────────────────

    def _manual(self, paths) -> dict:
        with self.database.read() as db:
            rows = db.execute("""SELECT m.* FROM manual_identities m JOIN file_instances fi
                ON fi.path=m.path AND fi.state='present' AND fi.instance_id=m.instance_id""").fetchall()
        return {r['path']: dict(r) for r in rows}

    def decisions(self, source: str) -> list[dict]:
        rows = self.repo.tracks_under(normalize_folder(source))
        manual = self._manual([r['path'] for r in rows])
        known = self._known_artists()
        by_folder: dict = {}
        for row in rows:
            by_folder.setdefault(os.path.dirname(row['path']), []).append(os.path.basename(row['path']))
        recurring = {folder: recurring_sides(names) for folder, names in by_folder.items()}
        learned_order = NameLessons(self.database).active()['order']
        dest = (self.status().get('dest') or '') if learned_order else ''
        sources = self.source_folders(dest) if dest else {}
        verified = FactStore(self.database).fill_facts({r['path'] for r in rows})   # what verified releases can add to a copy
        accepted = self._accepted_positions({r['path'] for r in rows}, manual)
        result = []
        for row in rows:
            tags = {'title': row['title'] or '', 'artist': row['artist'] or '', 'album': row['album'] or '',
                    'tracknumber': str(row['track_no']) if row['track_no'] else '',
                    'discnumber': str(row.get('disc_no') or ''), 'year': row.get('year') or ''}
            name = os.path.basename(row['path'])
            identity = manual.get(row['path'])
            by_you = bool(identity and identity['size'] == row['size'] and identity['mtime_ns'] == row['mtime_ns'])
            if by_you:
                recognized = Recognized(True, True, identity['title'], identity['artist'],
                                        (identity['album'],) if identity['album'] else (), 'verified_agreement')
            else:
                recognized = recognized_from_row(row)
            evidence = dict(known)
            evidence.update(recurring.get(os.path.dirname(row['path']), {}))
            folder = canonical_key(os.path.basename(os.path.dirname(row['path'])))
            if folder and folder != canonical_key(REVIEW_FOLDER):
                evidence[folder] = 'folder'
            if tags['artist'] and not is_unknown_name(tags['artist']):
                evidence[canonical_key(tags['artist'])] = 'tag'
            decision = decide(tags, name, recognized,
                              OrderHints(evidence, preferred_order=learned_order.get(
                                  self._lesson_scope(row['path'], dest, sources), '') if learned_order else ''))
            if by_you and decision.status == 'organize':
                decision = replace(decision, origin='manual')          # the person's own correction is not automatic recognition
            result.append({'row': row, 'tags': tags, 'name': name, 'recognized': recognized, 'decision': decision,
                           'facts': accepted.get(row['path']) or verified.get(row['path'], {})})
        self._unify_artist_spellings(result)
        return result

    def _accepted_positions(self, paths: set, manual: dict) -> dict:
        """{path: facts} for songs whose saved identity (title, artist, album) is exactly the catalogue suggestion the person accepted
        for them, when that suggestion knew where the recording sits on its one release. The person confirmed the recording, so its
        position may be filled in; any other correction of theirs brings nothing from a catalogue."""
        from meloshelf.infrastructure.fallback_store import FallbackStore
        mine = [p for p in manual if p in paths]
        if not mine:
            return {}
        answers = FallbackStore(self.database).get_many(mine)
        out = {}
        for path in mine:
            answer = answers.get(path) or {}
            chosen, place, saved = answer.get('chosen') or {}, answer.get('position'), manual[path]
            if not place or answer.get('rejected') or answer.get('level') != 'METADATA_SUGGESTED':
                continue
            if canonical_key(saved['title']) == canonical_key(chosen.get('title', ''))                     and canonical_key(saved['artist']) == canonical_key(chosen.get('artist', ''))                     and canonical_key(saved['album']) == canonical_key(place['release_title']):
                out[path] = {'album': place['release_title'], 'tracknumber': str(place['track']), 'tracktotal': str(place['track_total']),
                             'discnumber': str(place['disc']), 'disctotal': str(place['disc_total']), 'date': place.get('date') or '',
                             'confirmed_by_person': True}
        return out

    def _known_artists(self) -> dict:
        """Artists the library already knows well enough to trust as an artist: named on two or more tracks."""
        with self.database.read() as db:
            rows = db.execute("SELECT artist FROM tracks WHERE artist<>'' GROUP BY artist HAVING COUNT(*)>=2").fetchall()
        return {canonical_key(r['artist']): 'known_artist' for r in rows if not is_unknown_name(r['artist'])}

    def _folder_names(self, credits) -> dict:
        """{credit string: the canonical PRIMARY artist's folder name}. "Kygo, Selena Gomez" files under Kygo; the full credit
        stays in the tags. A merge or a MusicBrainz name the library already uses names the folder; spellings that differ only
        by case or accents share the most common one."""
        from meloshelf.infrastructure.artist_corrections import ArtistCorrections
        from meloshelf.infrastructure.artist_identity_store import ArtistLinks
        credits = [c for c in dict.fromkeys(credits) if c]
        if not credits:
            return {}
        analyse = self.repo.credit_analyser()
        state = ArtistCorrections(self.database).state()
        links = ArtistLinks(self.database).all()

        def canonical(name: str) -> str:
            named = (state.resolve(name) if state else None) or name
            link = links.get(canonical_key(named))
            if link and link.get('status') in ('linked', 'accepted') and link.get('mb_name'):
                return link['mb_name']
            return named

        primaries = {c: canonical(analyse(c).primary or c) for c in credits}
        spellings = canonical_spellings(list(primaries.values()))
        return {c: spellings.get(canonical_key(p), p) for c, p in primaries.items()}

    def _unify_artist_spellings(self, items: list[dict]) -> None:
        organized = [i for i in items if i['decision'].status == 'organize']
        names = self._folder_names([i['decision'].artist for i in organized])
        for item in organized:
            item['decision'] = dataclasses.replace(item['decision'], folder_artist=names.get(item['decision'].artist, ''))

    def _needing_recognition(self, items: list[dict]) -> list[str]:
        wanted = []
        for item in items:
            if item['row']['recording_status'] or item['recognized'] is not None:
                continue
            if needs_recognition(item['tags'], item['name'])[0]:
                wanted.append(item['row']['path'])
        return wanted

    @staticmethod
    def review_root(dest: str) -> str:
        return os.path.join(normalize_folder(dest), REVIEW_FOLDER)

    @staticmethod
    def review_prefixes(dest: str) -> tuple[str, ...]:
        """Every spelling of a review folder under this destination, existing or not (for startswith checks)."""
        root = normalize_folder(dest)
        return tuple(os.path.join(root, name) for name in (REVIEW_FOLDER, *LEGACY_REVIEW_FOLDERS))

    @staticmethod
    def review_roots(dest: str) -> list[str]:
        """The review folders that exist under this destination: the current one, and a legacy one not yet renamed."""
        root = normalize_folder(dest)
        paths = [os.path.join(root, name) for name in (REVIEW_FOLDER, *LEGACY_REVIEW_FOLDERS)]
        return [path for path in paths if os.path.isdir(path)]

    @staticmethod
    def _migrated_key(root: str) -> str:
        return f'review_folder_migrated:{root}'

    def _is_migrated(self, root: str) -> bool:
        with self.database.read() as db:
            return db.execute('SELECT 1 FROM app_settings WHERE key=?', (self._migrated_key(root),)).fetchone() is not None

    def migrate_review_folder(self, dest: str) -> str:
        """Bring a library made before the rename up to the current review folder name. Serialised, and the state is read
        again inside the lock, so concurrent callers never rename twice. Idempotent: a stop at any point recovers on the
        next call. Once a migration has finished, the destination is marked and later calls return at once, without
        checking the records again, until a legacy folder reappears on disk. Returns 'renamed' (renamed now), 'already'
        (nothing left to change, or the leftovers were fixed now), 'both_present' (nothing changed), 'blocked' (the rename
        or the rewrite failed; both folders stay readable and the next call retries) or 'none' (no review folder yet)."""
        root = normalize_folder(dest)
        current = os.path.join(root, REVIEW_FOLDER)
        with self._migrate_lock:
            legacy = [os.path.join(root, name) for name in LEGACY_REVIEW_FOLDERS if os.path.isdir(os.path.join(root, name))]
            if legacy:
                self._forget_migrated(root)                  # the old folder is back: its records are checked again
            if legacy and os.path.isdir(current):
                return 'both_present'
            if not legacy:
                if not os.path.isdir(current):
                    return 'none'
                if self._is_migrated(root):
                    return 'already'
                if not self._legacy_work_pending(root):
                    self._record_migrated(root)
                    return 'already'
                return self._rewrite_or_blocked(root, 'already')
            try:
                os.rename(legacy[0], current)
            except OSError as exc:
                log.warning('the review folder could not be renamed (%s); it stays readable under its old name', type(exc).__name__)
                return 'blocked'
            return self._rewrite_or_blocked(root, 'renamed')

    def _forget_migrated(self, root: str) -> None:
        with self.database.write() as db:
            db.execute('DELETE FROM app_settings WHERE key=?', (self._migrated_key(root),))

    def _record_migrated(self, root: str) -> None:
        with self.database.write() as db:
            db.execute('INSERT OR REPLACE INTO app_settings(key,value) VALUES(?,?)', (self._migrated_key(root), 'true'))

    def _legacy_work_pending(self, root: str) -> bool:
        """Read only: is any saved record still under a legacy review name, or a dismissed choice?"""
        with self.database.read() as db:
            for name in LEGACY_REVIEW_FOLDERS:
                head = name + '/'
                if db.execute("""SELECT 1 FROM organize_items i JOIN organize_runs r ON r.id=i.run_id
                                 WHERE r.dest_root=? AND i.relative >= ? AND i.relative < ? LIMIT 1""",
                              (root, head, name + '0')).fetchone():
                    return True
                legacy = os.path.join(root, name)
                if legacy_records_under(db, legacy) or json_setting_names_under(db, DISMISSED_SETTING, legacy):
                    return True
            return False

    def _rewrite_or_blocked(self, root: str, outcome: str) -> str:
        try:
            self._rewrite_review_paths(root)
        except Exception as exc:                 # never wedge listing, dismissals or a run on a database error
            log.error('the saved review paths could not be rewritten (%s); the next call retries', type(exc).__name__)
            return 'blocked'
        return outcome

    def _rewrite_review_paths(self, root: str) -> None:
        """Every saved path that names a legacy review folder now names the current one: the journal's relative paths, and
        the path-keyed records and dismissed choices (through the path registry). One transaction, which also marks the
        destination as migrated; running it again finds nothing left to change."""
        current = os.path.join(root, REVIEW_FOLDER)
        with self.database.write() as db:
            for name in LEGACY_REVIEW_FOLDERS:
                head = name + '/'
                db.execute("""UPDATE organize_items SET relative = ? || substr(relative, ?)
                              WHERE substr(relative, 1, ?) = ? AND run_id IN (SELECT id FROM organize_runs WHERE dest_root = ?)""",
                           (REVIEW_FOLDER + '/', len(head) + 1, len(head), head, root))
                legacy = os.path.join(root, name)
                rekey_folder(db, legacy, current)
                rekey_json_setting(db, DISMISSED_SETTING, legacy, current)
            db.execute('INSERT OR REPLACE INTO app_settings(key,value) VALUES(?,?)', (self._migrated_key(root), 'true'))

    def all_decisions(self, source: str, dest: str) -> list[dict]:
        """What is waiting in the source, plus what is already sitting in the review folder (so a corrected file can move)."""
        items = self.decisions(source)
        for review in self.review_roots(dest) if dest else []:
            items += self.decisions(review)
        return items

    def _existing(self, dest: str) -> set[str]:
        root = Path(dest)
        if not root.is_dir():
            return set()
        return {str(p.relative_to(root)).replace(os.sep, '/').lower() for p in root.rglob('*') if p.is_file()}

    def _work(self, source: str, dest: str, items: list[dict]) -> list[WorkItem]:
        organizer = self._organizer()
        organizer.adopt_unfinished(dest)       # a file a crash left published counts as organized before names are planned
        known = organizer.known_outputs(dest)
        mine = {i['row']['path'] for i in items}
        occupied = self._existing(dest) - {v['relative'].lower() for k, v in known.items() if k in mine}
        for path in mine:                                  # a file already inside the destination does not collide with itself
            try:
                rel = os.path.relpath(path, dest).replace(os.sep, '/')
            except ValueError:
                continue
            if not rel.startswith('..'):
                occupied.discard(rel.lower())
        entries = [PlanEntry(source=i['row']['path'], decision=i['decision'], extension=Path(i['row']['path']).suffix,
                             original_name=i['name']) for i in items]
        planned = plan_destinations(entries, destination_root=dest, occupied=occupied)
        by_source = {i['row']['path']: i for i in items}
        same_album: dict = {}
        for plan in planned:
            if plan.decision.status == 'organize' and plan.decision.album:
                same_album.setdefault((plan.decision.artist.lower(), plan.decision.album.lower()), []).append(plan.source)
        work = []
        for plan in planned:
            item = by_source[plan.source]
            item['paths'] = same_album.get((plan.decision.artist.lower(), plan.decision.album.lower()), [])
            item['decision'] = plan.decision
            decision = plan.decision
            work.append(WorkItem(source=plan.source, relative=plan.relative, kind=decision.status,
                                 tags={**fields_to_write(item['tags'], decision), **enriched_tags(item['tags'], decision, item.get('facts'))},
                                 cover='',
                                 reason=decision.origin if decision.status == 'organize' else decision.reason_code))
        return work

    # ── the read-only preview ────────────────────────────────────────────────────

    def preview(self, source: str, dest: str, *, scan: bool = False, merge: bool = False, merge_choices=None, merge_digest='') -> dict:
        """What would move where. Reads only; with ``scan`` it first indexes the folder (still read-only)."""
        source, dest = normalize_folder(source), normalize_folder(dest)
        try:
            check_destination(source, dest)
        except DestinationError as exc:
            return {'ok': False, 'code': exc.code}
        if scan:
            if self._thread and self._thread.is_alive():
                return {'ok': False, 'code': 'organize_running'}
            if not os.path.isdir(source):
                return {'ok': False, 'code': 'folder_not_found'}
            started = self.jobs.start_scan(source, purpose='organize_preview')
            if started.get('job_id'):
                self.jobs.wait(started['job_id'], 600)
        items = self.all_decisions(source, dest)
        work = self._work(source, dest, items)
        merge_report = self._merge_plan(source, dest) if merge else None
        if merge_report:
            if merge_digest and merge_report['digest']!=merge_digest:
                raise DestinationError('item_changed','Merge inputs changed; preview again')
            work=self._merge_work(work,merge_report,merge_choices)
            merge_report['expected_moves']=sum(not w.duplicate and os.path.normcase(os.path.realpath(w.source))!=os.path.normcase(os.path.realpath(os.path.join(dest,*w.relative.split('/')))) for w in work)
            merge_report['expected_skips']=sum(bool(w.duplicate) for w in work)
        needed = set(self._needing_recognition(items))
        size = sum(i['row']['size'] for i in items)
        organizer = self._organizer()
        same_volume = organizer.same_volume
        cross = sum(1 for w in work if not w.duplicate and (w.replacement or not same_volume(w.source, os.path.dirname(os.path.join(dest, *w.relative.split('/'))))))
        staging_bytes=sum(os.stat(w.source).st_size for w in work if not w.duplicate and (w.replacement or not same_volume(w.source,os.path.dirname(os.path.join(dest,*w.relative.split('/')))))) if merge else size
        in_place = sum(1 for w in work if os.path.normcase(os.path.realpath(w.source)) == os.path.normcase(os.path.realpath(os.path.join(dest, *w.relative.split('/')))))
        moves = [{'from': w.source, 'to': os.path.join(dest, *w.relative.split('/')), 'kind': w.kind}
                 for w in work if not w.duplicate and w.source not in needed and not os.path.normcase(w.source) == os.path.normcase(os.path.join(dest, *w.relative.split('/')))][:200]
        free = None
        try:
            from meloshelf.infrastructure.organizer import _nearest_existing
            import shutil
            free = (self.free_space or (lambda p: shutil.disk_usage(p).free))(_nearest_existing(dest))
        except OSError:
            pass
        return {'ok': True, 'source': source, 'dest': dest, 'total': len(items),
                'ready': sum(1 for i in items if i['decision'].status == 'organize' and i['row']['path'] not in needed),
                'will_recognise': len(needed),
                'review': sum(1 for i in items if i['decision'].status == 'review' and i['row']['path'] not in needed),
                'already_organized': in_place, 'moves': moves, 'cross_volume': cross,
                'bytes': size, 'free_bytes': free, 'enough_space': free is None or cross == 0 or free >= staging_bytes,
                'destination_exists': os.path.isdir(dest), 'merge': merge_report}

    def _merge_plan(self, source: str, dest: str) -> dict:
        from meloshelf.application.duplicate_merge import DuplicateEvidence
        # Index an already organized destination even when the application starts with an empty DB.
        if os.path.isdir(dest):
            started = self.jobs.start_scan(dest, purpose='organize_preview')
            if not started.get('job_id') or not self.jobs.wait(started['job_id'], 600):
                raise DestinationError('scan_failed', 'Destination indexing did not complete')
        return DuplicateEvidence(self.database).plan(source, dest)

    @staticmethod
    def _merge_work(work, report, choices):
        from meloshelf.infrastructure.organizer import DestinationError
        pairs={p['id']:p for p in report['comparisons']}
        selected={}
        for choice in choices or []:
            if not isinstance(choice,dict) or choice.get('id') not in pairs or choice.get('action') not in (
                    'keep_existing','use_incoming','keep_both','review_later'):
                raise DestinationError('item_changed','Duplicate review choice is stale or invalid')
            pair=pairs[choice['id']]
            path=pair['incoming']['path']
            if path in selected:
                raise DestinationError('item_changed','Choose one destination alternative per incoming file')
            selected[path]=(choice,pair)
        result=[]
        deferred=[]
        replacement_targets=set()
        for item in work:
            if item.source in selected:
                choice,pair=selected[item.source]
                action=choice['action']
            else:
                candidates=[p for p in report['comparisons'] if p['incoming']['path']==item.source]
                pair=next((p for p in candidates if p['action']=='skip_source'),None)
                action='keep_existing' if pair else 'review_later' if any(p['same_album_occurrence'] and p['evidence'] in (
                    'possible','confirmed_recording') for p in candidates) else 'keep_both'
                choice={}
            if action=='review_later':
                deferred.append(item.source)
                continue
            if action=='keep_both':
                result.append(replace(item,duplicate={}))
                continue
            data={'path':pair['existing']['path'],'sha256':pair['existing']['sha256'],
                  'source_sha256':pair['incoming']['sha256'],
                  'source_identity':pair['incoming'].get('file_identity'),
                  'existing_identity':pair['existing'].get('file_identity')}
            if action=='use_incoming':
                if (choice.get('confirmed') is not True or pair['existing'].get('location')!='destination' or
                        not pair['same_album_occurrence'] or pair['evidence']=='different_recording' or
                        pair['incoming'].get('decodable') is not True):
                    raise DestinationError('item_changed','Replacement needs confirmation, playable input and compatible album context')
                target=os.path.normcase(os.path.realpath(data['path']))
                if target in replacement_targets:
                    raise DestinationError('item_changed','Only one incoming file can replace a destination file')
                replacement_targets.add(target)
                result.append(replace(item,replacement=data,duplicate={}))
            elif item.reason not in ('manual','recognition') or choice:
                result.append(replace(item,duplicate=data))
            else:
                result.append(item)
        report['deferred_sources']=deferred
        report['proposed_replacements']=sum(bool(w.replacement) for w in result)
        return result

    # ── running ──────────────────────────────────────────────────────────────────

    def start(self, source: str, dest: str, *, offline: bool = False, merge: bool = False, merge_digest: str = '', merge_choices=None) -> dict:
        source, dest = normalize_folder(source), normalize_folder(dest)
        if merge and not merge_digest:
            return {'started': False, 'code': 'item_changed'}
        with self._lock:
            if (self._thread and self._thread.is_alive()) or self._undoing:
                return {'started': False, 'code': 'organize_running'}
            try:
                check_destination(source, dest)
            except DestinationError as exc:
                return {'started': False, 'code': exc.code}
            if not os.path.isdir(source):
                return {'started': False, 'code': 'folder_not_found'}
            self._control = None
            self._status.update({'source': source, 'dest': dest, 'run_id': '', 'scan_job': '', 'identify_job': '',
                                 'phases_seen': [], 'summary': {}, 'warnings': [], 'recognition_blocker': '', 'error_code': '',
                                 'scanned': 0, 'identify': {}, 'empty_reason': '', 'artwork': {},
                                 'started_at': self.clock(), 'phase': 'scanning'})   # never show the previous run's result
            self._thread = threading.Thread(target=self._guarded, args=(source, dest, offline, merge, merge_digest, merge_choices), name='organize', daemon=True)
            self._thread.start()
        return {'started': True}

    def pause(self) -> None:
        self._control = 'pause'

    def resume_merge(self):
        with self._lock:
            run_id=self._status.get('run_id')
            if self._thread and self._thread.is_alive():
                return {'started':False,'code':'organize_running'}
            if not run_id or not self._status.get('merge') or not self._organizer().run(run_id):
                return {'started':False,'code':'item_changed'}
            self._control=None
            def resume():
                try:
                    self._phase('moving')
                    state=self._organizer().execute(run_id,control=self._signal)
                    self._status['summary']=self.summary(run_id)
                    self._phase(state)
                except Exception:
                    log.exception('confirmed merge recovery failed')
                    self._fail('organize_failed')
            self._thread=threading.Thread(target=resume,name='merge-recovery',daemon=True)
            self._thread.start()
        return {'started':True}

    def cancel(self) -> None:
        with self._lock:
            idle = not (self._thread and self._thread.is_alive()) and self._status['phase'] in ('paused', 'interrupted')
            if not idle:
                self._control = 'cancel'
        if idle:                  # no worker is left to see the signal: a stop on a paused run ends it here
            self._phase('cancelled')

    def _signal(self):
        return self._control

    def _guarded(self, source: str, dest: str, offline: bool, merge: bool = False, merge_digest: str = '', merge_choices=None) -> None:
        try:
            self.run(source, dest, offline=offline, merge=merge, merge_digest=merge_digest, merge_choices=merge_choices)
        except DestinationError as exc:
            self._fail(exc.code)
        except Exception as exc:  # the worker must always end in a recorded state; detail goes to the log
            log.exception('organize workflow failed')
            self._fail('organize_failed')
            self._status['warnings'].append(type(exc).__name__)

    def _fail(self, code: str) -> None:
        with self._lock:
            self._status['error_code'] = code
        self._phase('failed')

    def _await(self, job_id: str) -> bool:
        """Wait for a job; False when the person paused or cancelled meanwhile (the job is stopped too)."""
        while not self.jobs.wait(job_id, 0.25):
            signal = self._signal()
            if signal == 'pause':
                self.jobs.pause(job_id)
                self.jobs.wait(job_id, 30)
                return False
            if signal == 'cancel':
                self.jobs.cancel(job_id)
                self.jobs.wait(job_id, 30)
                return False
        return True

    def run(self, source: str, dest: str, *, offline: bool = False, merge: bool = False, merge_digest: str = '', merge_choices=None) -> dict:
        """The whole workflow, synchronously. Returns the summary."""
        source, dest = normalize_folder(source), normalize_folder(dest)
        if not merge:
            self._status.pop('merge',None)
        with self._lock:
            self._status.update({'source': source, 'dest': dest, 'scanned': 0, 'identify': {}, 'empty_reason': '',
                                 'offline': bool(offline)})      # an offline run means nothing is sent afterwards either
            if not self._status['started_at']:
                self._status['started_at'] = self.clock()
        check_destination(source, dest)
        if self.migrate_review_folder(dest) == 'blocked':   # new songs must not start a second review folder
            self._fail('review_folder_locked')
            return {}
        self._organizer().adopt_unfinished(dest)      # settle what an interrupted run left, before anything is planned

        self._cover_cache = {}
        self._phase('scanning')
        for root in [source] + self.review_roots(dest):
            started = self.jobs.start_scan(root)
            if not started.get('job_id'):
                self._fail('folder_not_found')
                return {}
            self._status['scan_job'] = started['job_id']
            if not self._await(started['job_id']):
                return self._stopped()
            job = self.jobs.store.get(started['job_id'])
            if job and job['state'] in ('FAILED', 'failed'):
                self._fail('scan_failed')
                return {}

        self._phase('recognizing')
        items = self.all_decisions(source, dest)
        with self._lock:
            self._status['scanned'] = len(self.decisions(source))      # what THIS folder holds, not the whole library
        wanted = self._needing_recognition(items)
        if wanted:
            identify = self.jobs.start_identify(len(wanted), offline, paths=wanted)
            if identify.get('started') and identify.get('job_id'):      # a job started FOR this run, never one found lying around
                self._status['identify_job'] = identify['job_id']
                if not self._await(identify['job_id']):
                    return self._stopped()
                job = self.jobs.store.get(identify['job_id']) or {}
                counts = self.jobs.store.counters(job) if job else {}
                with self._lock:
                    self._status['identify'] = {'job': identify['job_id'], 'analysed': counts.get('done', 0) + counts.get('unmatched', 0) + counts.get('error', 0),
                                                'proposed': counts.get('done', 0), 'unknown': counts.get('unmatched', 0)}
                blocker = job.get('error_code') or ''
                if blocker:
                    self._status['recognition_blocker'] = blocker   # e.g. fpcalc_unavailable: those files wait in review
            elif not identify.get('nothing_to_do'):
                self._status['recognition_blocker'] = 'recognition_not_started'     # e.g. another identification is running

        if not self._enrich(offline):
            return self._stopped()
        self._phase('planning')
        items = self.all_decisions(source, dest)
        work = self._work(source, dest, items)
        if merge:
            merge_report = self._merge_plan(source, dest)
            if merge_digest and merge_report['digest'] != merge_digest:
                raise DestinationError('item_changed', 'Merge files changed since confirmation; preview again')
            self._status['merge'] = merge_report
            work = self._merge_work(work,merge_report,merge_choices)
        if not work:                                  # say WHY nothing happened instead of claiming an organized library
            reason = 'already_organized' if self._previously_organized(source, dest) else 'no_audio_files'
            with self._lock:
                self._status['empty_reason'] = reason
                self._status['summary'] = self._empty_summary(dest)
                if merge and merge_report.get('deferred_sources'):
                    self._status['empty_reason']=''
                    self._status['summary']['deferred_sources']=merge_report['deferred_sources']
            self._cover_cache = {}
            self._phase('completed')
            return self._status['summary']

        if self.covers is not None and not (merge and offline):
            self._phase('artwork')
            found = self._artwork(work, items)
            if found is None:
                return self._stopped()
            work = [replace(w, cover=found.get(w.source, '')) for w in work]

        self._phase('moving')
        organizer = self._organizer()
        run_id = organizer.create_run(source, dest, work)
        self._status['run_id'] = run_id
        self._persist()
        result = organizer.execute(run_id, control=self._signal)
        summary = self.summary(run_id)
        with self._lock:
            self._status['summary'] = summary
        phase = {'paused': 'paused', 'cancelled': 'cancelled', 'failed': 'failed'}.get(result, result)
        if result == 'failed':
            self._status['error_code'] = organizer.run(run_id)['message'] or 'organize_failed'
        if summary['total'] and summary['moved'] == 0 and summary['skipped'] == summary['total'] and summary['failed'] == 0:
            self._status['empty_reason'] = 'already_in_place'
        if result in ('completed', 'completed_with_errors') and not (merge and offline):
            self._embed_covers(source, dest)       # files moved by earlier runs get covers confirmed since
        self._cover_cache = {}                     # what a run found is only valid for that run
        self._phase(phase)
        return summary

    def _enrich(self, offline: bool) -> bool:
        """Settle the release facts (positions, dates, album artist) of what recognition approved, before the plan reads them. It is
        a help: a failure is logged and the run goes on, and pause and cancel are honoured. False when the person stopped the run."""
        if self.metadata is None:
            return True
        try:
            result = self.metadata(lambda: self._control in ('pause', 'cancel'), bool(offline))
            with self._lock:
                self._status['metadata'] = {k: result.get(k, 0) for k in ('albums_processed', 'albums_unchanged', 'requests', 'failed', 'tracks_enriched')}
        except Exception:                          # never lose a run to an enrichment problem
            log.warning('release facts could not be settled', exc_info=True)
        return self._control not in ('pause', 'cancel')

    def _artwork(self, work: list[WorkItem], items: list[dict]):
        """One cover lookup per album, between albums so pause and cancel are honoured.
        Returns {source path: cover file}, or None when stopped."""
        by_source = {i['row']['path']: i for i in items}
        albums: dict = {}
        found: dict = {}
        for w in work:
            item = by_source.get(w.source)
            if w.kind == 'organize' and item is not None and item['decision'].album:
                decision = item['decision']
                albums.setdefault((decision.artist.lower(), decision.album.lower()), []).append((w, item))
        with self._lock:
            self._status['artwork'] = {'done': 0, 'total': len(albums)}
        for n, members in enumerate(albums.values(), start=1):
            if self._control in ('pause', 'cancel'):
                return None
            first_work, first_item = members[0]
            try:
                cover = self.covers.cover_for(first_item['decision'], first_item) or ''
            except Exception:               # a cover that cannot be looked up is a missing cover, never a failed run
                log.warning('cover lookup failed', exc_info=True)
                cover = ''
            decision = first_item['decision']
            self._cover_cache[(decision.artist.lower(), decision.album.lower())] = cover
            for w, _ in members:
                found[w.source] = cover
            with self._lock:
                self._status['artwork'] = {'done': n, 'total': len(albums)}
        return found

    def apply_covers(self) -> int:
        """Embed each album's CONFIRMED cover in organized copies that lack one. Only copies are changed, never sources.
        Returns how many copies received a cover."""
        status = self.status()
        if status['phase'] in ('scanning', 'recognizing', 'planning', 'artwork', 'moving'):
            return 0                                # a run is in progress and will add covers itself
        return self._embed_covers(status.get('source') or '', status.get('dest') or '')

    def _embed_covers(self, source: str, dest: str) -> int:
        """Embed each album's CONFIRMED cover in organized files that lack one."""
        if self.covers is None or not dest or not os.path.isdir(dest):
            return 0
        organizer = self._organizer()
        albums: dict = {}
        reviews = self.review_prefixes(dest)
        for entry in self.decisions(dest):
            decision, path = entry['decision'], entry['row']['path']
            if decision.status == 'organize' and decision.album and not path.startswith(reviews):
                albums.setdefault((decision.artist, decision.album), []).append((path, decision))
        count = 0
        for members in albums.values():
            decision = members[0][1]
            key = (decision.artist.lower(), decision.album.lower())
            if key in self._cover_cache:
                cover = self._cover_cache[key]
            else:
                try:
                    cover = self.covers.cover_for(decision, {'paths': [p for p, _ in members]}) or ''
                except Exception:
                    log.warning('cover lookup failed', exc_info=True)
                    continue
            for path, _ in members:
                if cover and organizer.embed_cover_at(path, cover):
                    count += 1
        return count

    def _previously_organized(self, source: str, dest: str) -> bool:
        """True only when an earlier run for this very folder and destination completed and placed files."""
        with self.database.read() as db:
            row = db.execute("""SELECT 1 FROM organize_runs r JOIN organize_items i ON i.run_id=r.id
                                 WHERE r.source_root=? AND r.dest_root=? AND r.state IN ('completed','completed_with_errors')
                                   AND i.state='done' LIMIT 1""", (source, dest)).fetchone()
        return row is not None

    @staticmethod
    def _empty_summary(dest: str) -> dict:
        return {'run_id': '', 'state': 'completed', 'total': 0, 'moved': 0, 'sources_removed': 0, 'organized': 0,
                'organized_from_tags': 0, 'review': 0, 'recognized': 0, 'by_you': 0, 'skipped': 0, 'failed': 0, 'needs_recovery': 0,
                'tags_not_written': 0, 'dest': dest}

    def _stopped(self) -> dict:
        self._phase('paused' if self._control == 'pause' else 'cancelled')
        return {}

    # ── results ──────────────────────────────────────────────────────────────────

    def summary(self, run_id: str) -> dict:
        """Counts what really happened: placements that were verified, originals that were removed, files still waiting."""
        organizer = self._organizer()
        items = organizer.items(run_id)
        run = organizer.run(run_id)
        from meloshelf.infrastructure.replacement import payload
        recovery=[]
        for item in items:
            replacement=payload(item)
            if replacement and run:
                dest=Path(run['dest_root'])
                backup=dest.parent/('.'+dest.name+'-meloshelf-recovery')/run_id/str(item['seq'])/Path(replacement['path']).name
                if backup.is_file():
                    recovery.append(str(backup))
        placed = [i for i in items if i['state'] in ('done', 'skipped')]
        return {'run_id': run_id, 'state': run['state'] if run else '', 'total': len(items),
                'moved': sum(1 for i in items if i['state'] == 'done'),
                'sources_removed': sum(1 for i in items if i['state'] == 'done' and i['source_removed']),
                'organized': sum(1 for i in placed if i['kind'] == 'organize'),
                'review': sum(1 for i in placed if i['kind'] == 'review'),
                'organized_from_tags': sum(1 for i in placed if i['kind'] == 'organize' and i['reason'] == 'tags'),
                'recognized': sum(1 for i in placed if i['kind'] == 'organize' and i['reason'] == 'recognition'),
                'by_you': sum(1 for i in placed if i['kind'] == 'organize' and i['reason'] == 'manual'),
                'skipped': sum(1 for i in items if i['state'] == 'skipped'),
                'duplicate_sources_retained': [i['source_path'] for i in items if i['reason'] == 'duplicate_source_retained'],
                'deferred_sources': self._status.get('merge',{}).get('deferred_sources',[]),
                'replaced': sum(i['state']=='done' and i['reason'].startswith('duplicate_replacement:') for i in items),
                'replacement_recovery': recovery,
                'failed': sum(1 for i in items if i['state'] == 'failed'),
                'needs_recovery': sum(1 for i in items if i['state'] == 'failed' and i['error'] in ('source_not_removed', 'recovery_required', 'destination_unverified','replacement_required')),
                'tags_not_written': sum(1 for i in items if i['warning'] == 'tags_not_written'),
                'dest': run['dest_root'] if run else ''}

    # ── consolidating collaboration folders in an already-organized destination ──

    def consolidation_plan(self, dest: str, *, scan: bool = False) -> dict:
        """A dry run: which files sit under a collaboration or variant artist folder and where they would go. Changes nothing."""
        dest = normalize_folder(dest)
        if scan and os.path.isdir(dest):
            started = self.jobs.start_scan(dest)
            if started.get('job_id'):
                self.jobs.wait(started['job_id'], 600)
        reviews = self.review_prefixes(dest)
        rows = [r for r in self.repo.tracks_under(dest) if not r['path'].startswith(reviews) and r['artist']]
        names = self._folder_names([r['artist'] for r in rows])
        taken = {p.lower() for p in self._existing(dest)}
        moves, folders, conflicts = [], {}, 0
        for row in rows:
            parts = os.path.relpath(row['path'], dest).replace(os.sep, '/').split('/')
            if len(parts) < 2 or not os.path.isfile(row['path']):
                continue
            target = names.get(row['artist'], '')
            if not target or canonical_key(parts[0]) == canonical_key(target):
                continue                                              # already filed under the canonical artist
            relative = '/'.join([safe_component(target), *parts[1:]])
            entry = {'from': row['path'], 'to': os.path.join(dest, *relative.split('/')), 'relative': relative,
                     'credit': row['artist'], 'folder': parts[0], 'conflict': ''}
            if relative.lower() in taken:
                same = os.path.isfile(entry['to']) and self._same_bytes(row['path'], entry['to'])
                entry['conflict'] = 'duplicate' if same else 'renamed'
                conflicts += 1
            taken.add(relative.lower())
            moves.append(entry)
            folders[parts[0]] = folders.get(parts[0], 0) + 1
        movable = [m for m in moves if m['conflict'] != 'duplicate']
        return {'ok': True, 'dest': dest, 'moves': moves, 'total': len(moves), 'to_move': len(movable),
                'duplicates': sum(1 for m in moves if m['conflict'] == 'duplicate'),
                'renamed': sum(1 for m in moves if m['conflict'] == 'renamed'), 'conflicts': conflicts,
                'folders': [{'name': k, 'files': v} for k, v in sorted(folders.items(), key=lambda kv: (-kv[1], kv[0]))]}

    @staticmethod
    def _same_bytes(a: str, b: str) -> bool:
        from meloshelf.infrastructure.organizer import file_sha256
        try:
            return os.path.getsize(a) == os.path.getsize(b) and file_sha256(a) == file_sha256(b)
        except OSError:
            return False

    def consolidate(self, dest: str, *, confirm: bool = False) -> dict:
        """Move files out of collaboration folders into the canonical artist folder, through the journaled engine. Needs an
        explicit confirmation; never runs by itself. Byte-identical duplicates are left where they are for a person to judge."""
        if not confirm:
            raise PermissionError('consolidation needs explicit confirmation')
        dest = normalize_folder(dest)
        plan = self.consolidation_plan(dest)
        organizer = self._organizer()
        organizer.adopt_unfinished(dest)
        work = [WorkItem(source=m['from'], relative=m['relative'], kind='organize', reason='consolidation')
                for m in plan['moves'] if m['conflict'] != 'duplicate']
        if not work:
            return {'run_id': '', 'moved': 0, 'failed': 0, 'duplicates_left': plan['duplicates'], 'folders_removed': 0}
        before = self._folder_count(dest)
        run_id = organizer.create_run(dest, dest, work, check=False)
        organizer.execute(run_id)
        summary = self.summary(run_id)
        return {'run_id': run_id, 'moved': summary['moved'], 'failed': summary['failed'], 'duplicates_left': plan['duplicates'],
                'folders_removed': max(0, before - self._folder_count(dest)), 'needs_recovery': summary['needs_recovery']}

    @staticmethod
    def _folder_count(dest: str) -> int:
        return sum(1 for _ in Path(dest).rglob('*') if _.is_dir()) if os.path.isdir(dest) else 0

    def undo_consolidation(self, run_id: str) -> dict:
        """Put every file that run moved back where it was, through the same journaled engine."""
        organizer = self._organizer()
        run = organizer.run(run_id)
        if run is None:
            raise KeyError(run_id)
        dest = run['dest_root']
        back = []
        for item in organizer.items(run_id):
            if item['state'] != 'done':
                continue
            final = os.path.join(dest, *item['relative'].split('/'))
            if os.path.isfile(final):
                back.append(WorkItem(source=final, relative=os.path.relpath(item['source_path'], dest).replace(os.sep, '/'),
                                     kind='organize', reason='undo'))
        if not back:
            return {'run_id': '', 'moved': 0, 'failed': 0}
        undo_id = organizer.create_run(dest, dest, back, check=False)
        organizer.execute(undo_id)
        summary = self.summary(undo_id)
        return {'run_id': undo_id, 'moved': summary['moved'], 'failed': summary['failed']}

    # ── a person identifies several files at once ───────────────────────────────

    def _review_entries(self, dest: str) -> dict:
        entries = {}
        for review in self.review_roots(dest):
            entries.update({os.path.normcase(e['row']['path']): e for e in self.decisions(review) if os.path.isfile(e['row']['path'])})
        return entries

    def validate_review(self, items: list[dict]) -> dict:
        """What saving these edits would do, per file. Changes nothing."""
        dest = self.status().get('dest') or ''
        if dest:
            self._organizer().adopt_unfinished(dest)       # a crashed move is settled before judging what is still waiting
        entries = self._review_entries(dest) if dest else {}
        manual = self._manual(None)
        results = []
        for item in items:
            path = str(item.get('path') or '')
            title, artist, album = (str(item.get(k) or '').strip() for k in ('title', 'artist', 'album'))
            entry = entries.get(os.path.normcase(path))
            result = {'path': path, 'name': os.path.basename(path), 'title': title, 'artist': artist, 'album': album,
                      'errors': [], 'to': '', 'status': 'ready'}
            if entry is None:
                result.update(status='not_in_review', errors=['not_in_review'])
                results.append(result)
                continue
            real = entry['row']['path']
            if not title:
                result['errors'].append('title_required')
            if not artist:
                result['errors'].append('artist_required')
            if result['errors']:
                result['status'] = 'incomplete'
            else:
                current = manual.get(real)
                same_file = current and current['size'] == entry['row']['size'] and current['mtime_ns'] == entry['row']['mtime_ns']
                if same_file and (current['title'], current['artist'], current['album']) != (title, artist, album) \
                        and not item.get('overwrite'):
                    result.update(status='conflict', errors=['conflict_existing_decision'])
                result['to'] = self._target_for(dest, entry, title, artist, album)
            result['path'] = real
            results.append(result)
        count = lambda s: sum(1 for r in results if r['status'] == s)      # noqa: E731
        return {'items': results, 'ready': count('ready'), 'incomplete': count('incomplete'), 'conflict': count('conflict'),
                'not_in_review': count('not_in_review'), 'modified': len(results)}

    def _target_for(self, dest: str, entry: dict, title: str, artist: str, album: str) -> str:
        recognized = Recognized(True, True, title, artist, (album,) if album else (), 'verified_agreement')
        decision = decide(entry['tags'], entry['name'], recognized)
        planned = plan_destinations([PlanEntry(source=entry['row']['path'], decision=decision, extension=Path(entry['row']['path']).suffix,
                                               original_name=entry['name'])], destination_root=dest)
        return os.path.join(dest, *planned[0].relative.split('/'))

    def apply_review(self, items: list[dict], batch_id: str = '') -> dict:
        """Save every valid edit, then move exactly those files through the journaled engine. Partial success is normal:
        files that fail keep their saved decision and stay in the review folder for a safe retry."""
        validation = self.validate_review(items)
        usable = [r for r in validation['items'] if r['status'] == 'ready']
        skipped = [{'path': r['path'], 'name': r['name'], 'code': r['errors'][0]} for r in validation['items'] if r['status'] != 'ready']
        moved, failed = 0, []
        if usable:
            self._save_identities(usable)
            self._learn_from(usable, batch_id)
            outcome = self._run_review({r['path'] for r in usable}, batch_id)
            for entry in outcome:
                if entry['state'] == 'done':
                    moved += 1
                elif entry['state'] == 'skipped':
                    skipped.append({'path': entry['source_path'], 'name': os.path.basename(entry['source_path']), 'code': 'already_in_place'})
                else:
                    failed.append({'path': entry['source_path'], 'name': os.path.basename(entry['source_path']),
                                   'code': entry['error'] or 'move_failed'})
        report = {'saved': len(usable), 'moved': moved, 'skipped': skipped, 'failed': failed,
                  'modified': validation['modified'], 'validation': validation}
        with self._lock:
            self._status['batch'] = {**{k: report[k] for k in ('saved', 'moved', 'skipped', 'failed', 'modified')},
                                     'batch_id': batch_id}
            self._persist()
        return report

    def _save_identities(self, usable: list[dict]) -> None:
        now = self.clock()
        with self.database.write() as db:
            for r in usable:
                stat = os.stat(r['path'])
                instance = db.execute("SELECT instance_id FROM file_instances WHERE path=? AND state='present'", (r['path'],)).fetchone()
                db.execute("""INSERT INTO manual_identities(path,size,mtime_ns,title,artist,album,created_at,instance_id) VALUES(?,?,?,?,?,?,?,?)
                              ON CONFLICT(path) DO UPDATE SET size=excluded.size, mtime_ns=excluded.mtime_ns, title=excluded.title,
                              artist=excluded.artist, album=excluded.album, created_at=excluded.created_at, instance_id=excluded.instance_id""",
                           (r['path'], stat.st_size, stat.st_mtime_ns, r['title'], r['artist'], r['album'], now,
                            instance['instance_id'] if instance else ''))

    def source_folders(self, dest: str) -> dict:
        """{destination-relative path: the folder the song was taken from}. The latest run wins. Moves inside the library
        (a saved fix, an undo putting a song back in review) are not where a song came from, so they are skipped."""
        with self.database.read() as db:
            rows = db.execute("""SELECT i.relative, i.source_path FROM organize_items i JOIN organize_runs r ON r.id=i.run_id
                                 WHERE r.dest_root=? AND i.state IN ('done','skipped') ORDER BY r.created_at, i.seq""",
                              (str(dest),)).fetchall()
        return {row['relative']: os.path.dirname(row['source_path']) for row in rows
                if not _inside(row['source_path'], dest)}

    @staticmethod
    def _lesson_scope(path: str, dest: str, sources: dict) -> str:
        """Where an order lesson applies: the folder the song came from. Songs from every folder wait together in
        review, so their current folder would mix sources that name files differently."""
        if dest:
            try:
                origin = sources.get(os.path.relpath(path, dest).replace(os.sep, '/'))
            except ValueError:                                     # another drive
                origin = None
            if origin:
                return origin
        return folder_key(path)

    def _learn_from(self, usable: list[dict], batch_id: str) -> None:
        """Remember what these fixes say about file names. Learning is a help, never a reason for a save to fail."""
        try:
            dest = self.status().get('dest') or ''
            sources = self.source_folders(dest) if dest else {}
            NameLessons(self.database).learn(batch_id, [{'path': r['path'], 'name': r['name'], 'title': r['title'],
                                                         'artist': r['artist'], 'scope': self._lesson_scope(r['path'], dest, sources)}
                                                        for r in usable])
        except Exception:                                          # noqa: BLE001
            log.warning('could not record what the fixes taught', exc_info=True)

    def _run_review(self, only: set, batch_id: str = '') -> list[dict]:
        """Move just these review files. No library scan and no recognition: the corrected identity is the evidence."""
        status = self.status()
        source, dest = status.get('source') or '', status.get('dest') or ''
        if not source or not dest:
            raise ValueError('Nothing has been organized yet.')
        with self._lock:
            self._status.update({'phases_seen': [], 'summary': {}, 'warnings': [], 'error_code': '', 'empty_reason': ''})
        self._cover_cache = {}
        self._phase('planning')
        organizer = self._organizer()
        wanted = {os.path.normcase(p) for p in only}
        items = [e for root in self.review_roots(dest) for e in self.decisions(root) if os.path.normcase(e['row']['path']) in wanted]
        work = self._work(source, dest, items)
        if self.covers is not None:
            self._phase('artwork')
            found = self._artwork(work, items)
            if found is not None:
                work = [replace(w, cover=found.get(w.source, '')) for w in work]
        self._phase('moving')
        run_id = organizer.create_run(source, dest, work)
        self._status['run_id'] = run_id
        self._persist()
        if batch_id:
            before = {i['row']['path']: {
                'db': {k: i['tags'].get(k, '') for k in RESTORED_FIELDS},
                'file': _baseline(i['row']['path']),
            } for i in items}
            self._record_run(batch_id, run_id, before)
        result = organizer.execute(run_id, control=self._signal)
        with self._lock:
            self._status['summary'] = self.summary(run_id)
        self._cover_cache = {}
        self._phase({'paused': 'paused', 'cancelled': 'cancelled', 'failed': 'failed'}.get(result, result))
        return organizer.items(run_id)

    def start_review(self, items: list[dict]) -> dict:
        with self._lock:
            if (self._thread and self._thread.is_alive()) or self._undoing:
                return {'started': False, 'code': 'organize_running'}
            self._control = None
            batch_id = uuid.uuid4().hex[:12]
            self.store.set_setting(_batch_key(batch_id), {'runs': [], 'undone': False})
            self._status['batch'] = {}
            self._thread = threading.Thread(target=self._guarded_review, args=(items, batch_id), name='organize-review',
                                            daemon=True)
            self._thread.start()
        return {'started': True, 'batch_id': batch_id}

    def _guarded_review(self, items: list[dict], batch_id: str = '') -> None:
        try:
            self.apply_review(items, batch_id)
        except Exception as exc:
            log.exception('review batch failed')
            self._fail('organize_failed')
            self._status['warnings'].append(type(exc).__name__)

    def undo_review(self, batch_id: str) -> dict:
        """Put back in the review folder, under their original names, every file a saved batch moved. Each file is checked
        first: it must still be at its organized place and unchanged since the move, and its review name must be free. The
        saved identity of the files that go back is cleared, so they wait in review again. A batch can be undone once; a
        second call moves nothing."""
        key = _batch_key(batch_id)
        with self._lock:
            if self._busy_locked():
                raise OrganizeBusy('an organize run is in progress')
            record = self.store.get_setting(key, None) if batch_id else None
            if record is None:
                raise UnknownReviewBatch(batch_id)
            if record.get('undone'):
                return {'moved_back': 0, 'failed': 0, 'tags_kept': 0}
            self._undoing = True
        try:
            plans, failed = self._plan_undo(record)     # every refusal happens here, before the batch is marked undone
            with self._lock:
                record['undone'] = True                 # marked before any file moves: a second request moves nothing
                self.store.set_setting(key, record)
            NameLessons(self.database).forget_batch(batch_id)   # an undone fix teaches nothing
            return self._execute_undo(plans, failed)
        finally:
            with self._lock:
                self._undoing = False

    def _plan_undo(self, record: dict) -> tuple[list[dict], int]:
        """Decide everything an undo can refuse, before any file moves or the batch is marked undone. Checks the copies the
        whole batch needs against free space, then journals one undo run per save run. If any refusal happens, the runs
        journaled so far are removed, so the batch stays exactly as it was and can be undone later."""
        plans, failed = [], 0
        try:
            for run_id in record['runs']:
                organizer = self._organizer()
                run = organizer.run(run_id)
                if run is None:
                    continue
                dest = run['dest_root']
                if self.migrate_review_folder(dest) == 'blocked':   # the journal must name the current review folder
                    raise ReviewFolderLocked(dest)
                organizer.adopt_unfinished(dest)
                review = self.review_root(dest)
                back, targets = [], []
                for item in organizer.items(run_id):
                    if item['state'] != 'done':
                        continue
                    final = Path(dest, *item['relative'].split('/'))
                    recorded = item['source_path']
                    original = _renamed_review_path(recorded, normalize_folder(dest))
                    relative = os.path.relpath(original, dest).replace(os.sep, '/')
                    before = record.get('before', {})
                    saved = before.get(recorded) or before.get(original) or {}
                    if not self._unchanged_since_move(final, item) or not _inside(original, review) or os.path.lexists(original):
                        failed += 1
                        continue
                    baseline = saved.get('file')
                    tags = {}
                    if baseline is not None and self.tagger:
                        wanted = {k: baseline.get(k, '') for k in RESTORED_FIELDS}
                        current = read_tags(final)
                        if any(current.get(k, '') != wanted[k] for k in RESTORED_FIELDS):
                            tags = wanted
                    back.append(WorkItem(source=str(final), relative=relative, kind='review', reason='undo', tags=tags))
                    # the review path, spelled as the move records it
                    targets.append((original, str(Path(dest, *relative.split('/'))), saved, baseline is None))
                if not back:
                    continue
                if any(w.tags for w in back):
                    organizer = self._organizer(restore=True)     # restored tags go through a verified copy: every byte is copied
                plans.append({'organizer': organizer, 'dest': dest, 'back': back, 'targets': targets})
            needed: dict[str, int] = {}
            for plan in plans:
                needed[plan['dest']] = needed.get(plan['dest'], 0) + plan['organizer'].copy_bytes(plan['dest'], plan['back'])
            for dest, bytes_needed in needed.items():
                self._organizer().check_room(dest, bytes_needed)
            for plan in plans:
                plan['undo_id'] = plan['organizer'].create_run(plan['dest'], plan['dest'], plan['back'], check=False)
        except BaseException:
            self._discard_runs([p['undo_id'] for p in plans if 'undo_id' in p])
            raise
        return plans, failed

    def _discard_runs(self, run_ids: list[str]) -> None:
        """Remove undo runs that were journaled but never executed. Nothing was moved under them."""
        if not run_ids:
            return
        with self.database.write() as db:
            for run_id in run_ids:
                db.execute('DELETE FROM organize_items WHERE run_id=?', (run_id,))
                db.execute('DELETE FROM organize_runs WHERE id=?', (run_id,))

    def _execute_undo(self, plans: list[dict], failed: int) -> dict:
        """Move each planned file back through the journaled engine. A file whose pre-save tags were rewritten by the save
        gets them restored on the verified copy, inside the move: a failed restore leaves the organized original where it is.
        A file whose pre-save tags could not be read is moved back with the tags it has (tags_kept), never guessed at."""
        moved_back = kept = 0
        for plan in plans:
            organizer, undo_id, targets = plan['organizer'], plan['undo_id'], plan['targets']
            organizer.execute(undo_id)
            done = [t for t, i in zip(targets, organizer.items(undo_id)) if i['state'] == 'done']
            moved_back += len(done)
            failed += len(targets) - len(done)
            with self.database.write() as db:
                for original, path, saved, unknown in done:
                    db.execute('DELETE FROM manual_identities WHERE path=?', (path,))
                    if unknown:
                        kept += 1
                    elif saved:
                        values = saved['db']
                        db.execute('UPDATE tracks SET title=?, artist=?, album=? WHERE path=?',
                                   (values.get('title', ''), values.get('artist', ''), values.get('album', ''), path))
        return {'moved_back': moved_back, 'failed': failed, 'tags_kept': kept}

    def _record_run(self, batch_id: str, run_id: str, before: dict) -> None:
        """``before`` is each file's title, artist and album as the review folder had them, so an undo can put them back."""
        with self._lock:
            key = _batch_key(batch_id)
            record = self.store.get_setting(key, None) or {'runs': [], 'undone': False, 'before': {}}
            self.store.set_setting(key, {**record, 'runs': [*record['runs'], run_id],
                                         'before': {**record.get('before', {}), **before}})

    @staticmethod
    def _unchanged_since_move(final: Path, item: dict) -> bool:
        """The organized file is still exactly the bytes the move published (the journal's size and checksum)."""
        try:
            return (final.is_file() and final.stat().st_size == item['final_size']
                    and file_sha256(str(final)) == item['final_sha'])
        except OSError:
            return False

    # ── a person identifies a file ───────────────────────────────────────────────

    def resolve(self, path: str, *, title: str, artist: str, album: str = '') -> None:
        title, artist, album = title.strip(), artist.strip(), album.strip()
        if not title or not artist:
            raise ValueError('A title and an artist are required.')
        stat = os.stat(path)
        with self.database.write() as db:
            instance = db.execute("SELECT instance_id FROM file_instances WHERE path=? AND state='present'", (path,)).fetchone()
            db.execute("""INSERT INTO manual_identities(path,size,mtime_ns,title,artist,album,created_at,instance_id) VALUES(?,?,?,?,?,?,?,?)
                          ON CONFLICT(path) DO UPDATE SET size=excluded.size, mtime_ns=excluded.mtime_ns, title=excluded.title,
                          artist=excluded.artist, album=excluded.album, created_at=excluded.created_at, instance_id=excluded.instance_id""",
                       (path, stat.st_size, stat.st_mtime_ns, title, artist, album, self.clock(),
                        instance['instance_id'] if instance else ''))
