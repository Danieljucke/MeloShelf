"""HTTP-facing logic for organizing: preview, start, control, the organized library, review, resolve, open folder.

Every refusal carries a registered code. Folder actions are limited to the destination the person configured: a request
cannot ask MeloShelf to open or write anywhere else.
"""
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

from meloshelf.application import error_codes as ec
from meloshelf.application.organize_service import (DISMISSED_SETTING, OrganizeBusy, ReviewFolderLocked, UnknownReviewBatch,
                                                    _inside)
from meloshelf.infrastructure.name_lessons import NameLessons
from meloshelf.infrastructure.organizer import DestinationError
from meloshelf.domain.name_learning import apply_spelling, clean_title
from meloshelf.domain.organize import LEGACY_REVIEW_FOLDERS, REVIEW_FOLDER
from meloshelf.domain.outcomes import describe
from meloshelf.infrastructure.fingerprint import no_console_options
from meloshelf.domain.review_groups import group_review_items, is_generic_name

_STATUS = {'organize_running': 409, 'folder_not_found': 400}
DISMISS_LIMIT = 5000
SOURCE_SETTING = 'organize_source'
DEST_SETTING = 'organize_dest'
DEFAULT_DEST_NAME = 'Organized music'


def default_folders(home: Path) -> tuple[str, str]:
    """First-run pair. The source is the Music folder when there is one; otherwise it is left empty so the person chooses it.
    The destination is ``Organized music`` in the profile and is never nested in the source."""
    music = home / 'Music'
    source = str(music) if music.is_dir() else ''
    return source, str(home / DEFAULT_DEST_NAME)


def remembered_folders(server) -> dict:
    source = server.store.get_setting(SOURCE_SETTING, None)
    dest = server.store.get_setting(DEST_SETTING, None)
    if isinstance(source, str) and isinstance(dest, str) and source and dest:
        result={'source': source, 'dest': dest, 'remembered': True}
        if server.store.get_setting('organize_merge',False):
            result['merge']=True
        return result
    source, dest = default_folders(Path.home())
    return {'source': source, 'dest': dest, 'remembered': False}


def open_in_explorer(path: str) -> None:
    if sys.platform == 'win32':
        os.startfile(path)  # noqa: S606  (the destination the person chose, opened in their own file manager)
    elif sys.platform == 'darwin':
        subprocess.Popen(['open', path])
    else:
        subprocess.Popen(['xdg-open', path])


_PICKER = """
import tkinter, tkinter.filedialog
root = tkinter.Tk(); root.withdraw(); root.attributes('-topmost', True)
print(tkinter.filedialog.askdirectory(title=%r) or '', end='')
"""


def choose_folder_dialog(title: str) -> str:
    """The native chooser itself; run in a child process (see ``picker_command``). '' when cancelled."""
    import tkinter
    import tkinter.filedialog
    root = tkinter.Tk()
    root.withdraw()
    root.attributes('-topmost', True)
    return tkinter.filedialog.askdirectory(title=title) or ''


def picker_command(title: str) -> list:
    """Source: a tiny inline script. Packaged executable: ``sys.executable`` is the app itself, so it is asked to run only the
    chooser (``--pick-folder``) instead of being started again."""
    if getattr(sys, 'frozen', False):
        return [sys.executable, '--pick-folder', title]
    return [sys.executable, '-c', _PICKER % title]


def pick_folder(kind: str) -> str:
    """A native folder chooser, run in its own process so it cannot disturb the server. '' when cancelled."""
    title = 'Choose the folder with your music' if kind == 'source' else 'Choose where the organized music goes'
    result = subprocess.run(picker_command(title), capture_output=True, text=True, timeout=300, **no_console_options())
    if result.returncode != 0:
        raise OSError('the folder chooser could not open')
    return result.stdout.strip()


def choose_file_dialog(kind: str) -> str:
    import tkinter
    from tkinter import filedialog
    root = tkinter.Tk()
    root.withdraw()
    root.attributes('-topmost', True)
    try:
        if kind == 'save':
            return filedialog.asksaveasfilename(title='Save library backup', defaultextension='.zip', filetypes=[('MeloShelf backup', '*.zip')]) or ''
        if kind == 'folder':
            return filedialog.askdirectory(title='Choose a new restore profile folder', mustexist=False) or ''
        return filedialog.askopenfilename(title='Choose library backup', filetypes=[('MeloShelf backup', '*.zip')]) or ''
    finally:
        root.destroy()


def pick_file(kind: str) -> str:
    if kind not in ('save', 'open', 'folder'):
        raise ValueError('Unsupported file dialog')
    command = ([sys.executable, '--pick-file', kind] if getattr(sys, 'frozen', False) else
               [sys.executable, '-c', 'from meloshelf.application.organize_api import choose_file_dialog;print(choose_file_dialog(%r),end="")' % kind])
    result = subprocess.run(command, capture_output=True, text=True, timeout=300, **no_console_options())
    if result.returncode:
        raise OSError('The file chooser could not open')
    return result.stdout.strip()


def _folders(payload: dict):
    source, dest = payload.get('source'), payload.get('dest')
    if not isinstance(source, str) or not isinstance(dest, str) or not source.strip() or not dest.strip():
        return None
    return source.strip(), dest.strip()


def get(server, route: str, query: dict) -> tuple[int, dict]:
    service = server.organizer
    if route == '/api/organize/status':
        status = service.status()
        if status.get('recognition_blocker'):
            outcome = describe(status['recognition_blocker'])
            status['blocker'] = {'code': status['recognition_blocker'], 'label': outcome.label, 'hint': outcome.hint}
        return 200, status
    if route == '/api/organize/review':
        items = review_items(server)
        waiting = [item for item in items if not item['dismissed']]
        check = getattr(server, 'name_check', None)
        progress = {'running': False, 'done': 0, 'total': 0}
        if check is not None:
            _add_catalog_matches(check, items)
            check.ensure([{'path': i['path'], 'name': i['name']} for i in waiting],
                         offline=bool(service.status().get('offline')))
            progress = check.status()
        known = _artist_names(server)
        return 200, {'items': items, 'groups': group_review_items(waiting, known), 'counts': _review_counts(items),
                     'name_check': progress, 'rejected_suggestions': sum(1 for i in items if i.get('rejected_suggestion'))}
    if route == '/api/organize/library':
        return 200, library(server)
    if route == '/api/organize/folders':
        return 200, remembered_folders(server)
    if route == '/api/organize/lessons':
        return 200, {'lessons': NameLessons(server.organizer.database).listing()}
    return 404, ec.body('not_found')


def post(server, path: str, payload: dict) -> tuple[int, dict]:
    service = server.organizer
    if path == '/api/organize/preview':
        folders = _folders(payload)
        if folders is None:
            return 400, ec.body('folder_not_found')
        try:
            result = service.preview(*folders, scan=bool(payload.get('scan')), merge=payload.get('merge') is True,
                                     merge_choices=payload.get('merge_choices',[]),merge_digest=str(payload.get('merge_digest') or ''))
        except DestinationError as exc:
            return 409, ec.body(exc.code if exc.code in ec.MESSAGES else 'organize_failed')
        if not result['ok']:
            return 400, ec.body(result['code'])
        server.store.set_setting(SOURCE_SETTING, folders[0])
        server.store.set_setting(DEST_SETTING, folders[1])
        if 'merge' in payload:
            server.store.set_setting('organize_merge',payload.get('merge') is True)
        return 200, result
    if path == '/api/organize/start':
        folders = _folders(payload)
        if folders is None:
            return 400, ec.body('folder_not_found')
        result = service.start(*folders, offline=bool(payload.get('offline')), merge=payload.get('merge') is True,
                               merge_digest=str(payload.get('merge_digest') or ''),merge_choices=payload.get('merge_choices',[]))
        if result['started']:
            return 202, {'started': True}
        return _STATUS.get(result['code'], 400), ec.body(result['code'])
    if path == '/api/organize/control':
        action = payload.get('action')
        if action not in ('pause', 'cancel'):
            return 400, ec.body('organize_action_invalid')
        service.pause() if action == 'pause' else service.cancel()
        return 200, {'ok': True}
    if path == '/api/organize/resume':
        result=service.resume_merge()
        return (202,result) if result['started'] else (409,ec.body(result['code']))
    if path in ('/api/organize/consolidate/preview', '/api/organize/consolidate/apply', '/api/organize/consolidate/undo'):
        return consolidation(server, path, payload)
    if path == '/api/organize/review/dismiss':
        return dismiss_review(server, payload)
    if path == '/api/organize/lessons/forget':
        forgotten = NameLessons(server.organizer.database).forget(str(payload.get('kind') or ''), str(payload.get('key') or ''))
        return 200, {'forgotten': forgotten}
    if path == '/api/organize/resolve-many':
        items = payload.get('items')
        if not isinstance(items, list) or not items or len(items) > 500 or not all(isinstance(i, dict) for i in items):
            return 400, ec.body('items_required')
        clean = [{'path': str(i.get('path') or ''), 'title': str(i.get('title') or ''), 'artist': str(i.get('artist') or ''),
                  'album': str(i.get('album') or ''), 'overwrite': bool(i.get('overwrite'))} for i in items]
        if payload.get('dry_run'):
            return 200, service.validate_review(clean)
        result = service.start_review(clean)
        return (202, {'started': True, 'batch_id': result['batch_id']}) if result['started'] else (409, ec.body(result['code']))
    if path == '/api/organize/review/undo':
        try:
            return 200, service.undo_review(str(payload.get('batch_id') or ''))
        except OrganizeBusy:
            return 409, ec.body('organize_running')
        except UnknownReviewBatch:
            return 404, ec.body('review_batch_unknown')
        except ReviewFolderLocked:
            return 409, ec.body('review_folder_locked')
        except DestinationError as exc:
            # refused before anything moved: the batch is still undoable once the folder can take the copies
            return 409, ec.body(exc.code if exc.code in ec.MESSAGES else 'organize_failed')
    if path == '/api/organize/resolve':
        try:
            service.resolve(str(payload.get('path') or ''), title=str(payload.get('title') or ''),
                            artist=str(payload.get('artist') or ''), album=str(payload.get('album') or ''))
        except ValueError as exc:
            return 400, ec.from_text(str(exc))
        except OSError:
            return 404, ec.body('file_missing')
        return 200, {'saved': True}
    if path == '/api/organize/open':
        dest = service.status().get('dest') or ''
        if not dest or not Path(dest).is_dir():
            return 409, ec.body('nothing_organized_yet')
        server.explorer_opener(dest)           # always the configured destination, never a path from the request
        return 200, {'opened': True}
    if path in ('/api/organize/suggestions/reject', '/api/organize/suggestions/reconsider'):
        paths = payload.get('paths')
        if not isinstance(paths, list) or not paths or len(paths) > 5000 or not all(isinstance(p, str) for p in paths):
            return 400, ec.body('paths_required')
        from meloshelf.infrastructure.fallback_store import FallbackStore
        reject = path.endswith('/reject')
        return 200, {'saved': True, 'changed': FallbackStore(server.organizer.database).set_rejected(paths, reject)}
    if path == '/api/organize/art/accept':
        album, artist = str(payload.get('album') or ''), str(payload.get('artist') or '')
        if not album or not artist or not server.album_art.accept(album, artist):
            return 404, ec.body('no_album_cover')
        return 200, {'accepted': True, 'covers_added': server.organizer.apply_covers()}
    if path == '/api/organize/pick':
        try:
            chosen = server.folder_picker(payload.get('kind') if payload.get('kind') in ('source', 'dest') else 'source')
            return 200, {'path': os.path.normpath(chosen) if chosen else ''}      # the dialog answers with forward slashes
        except (OSError, subprocess.SubprocessError):
            return 503, ec.body('folder_pick_unavailable')
    return 404, ec.body('not_found')


def _add_catalog_matches(check, items: list[dict]) -> None:
    """Put the recording found by the song's name first among its suggestions. Found by name, never by sound: the
    person confirms it. An album is named only when the recording appears on exactly one."""
    answers = check.results([item['path'] for item in items])
    for item in items:
        answer = answers.get(item['path'])
        chosen = (answer or {}).get('chosen') or {}
        if not answer or answer.get('level') != 'METADATA_SUGGESTED' or not chosen.get('title') or not chosen.get('artist'):
            continue
        if answer.get('rejected'):                  # the person said no: it is not offered again unless they reconsider
            item['rejected_suggestion'] = True
            continue
        releases = list(dict.fromkeys(r for r in chosen.get('releases') or [] if r))
        candidate = {'source': 'catalog', 'title': chosen['title'], 'artist': chosen['artist'],
                     'album': releases[0] if len(releases) == 1 else '',
                     'strong': bool(answer.get('strong')), 'evidence': 'catalog', 'why': _why(answer, releases)}
        if answer.get('position'):
            candidate['position'] = answer['position']
        item['candidates'].insert(0, candidate)


def _why(answer: dict, releases: list) -> list:
    """Why a suggestion is not certain, as stable codes the page words: it was found by NAME, never by sound; whether the length
    agrees; and whether the recording is on one release or several (then no album and no track number is offered)."""
    why = ['by_name']
    why.append('length_agrees' if answer.get('strong') else 'length_not_checked')
    if len(releases) > 1:
        why.append('several_releases')
    elif not releases:
        why.append('no_release')
    return why


def review_items(server) -> list[dict]:
    dest = server.organizer.status().get('dest') or ''
    if not dest:
        return []
    server.organizer.migrate_review_folder(dest)
    reviews = server.organizer.review_roots(dest)
    if not reviews:
        return []
    origins = _origin_folders(server, dest)
    dismissed = _dismissed_keys(server)
    learned = NameLessons(server.organizer.database).active()
    items = []
    for entry in (e for review in reviews for e in server.organizer.decisions(review)):
        decision = entry['decision']
        if decision.status != 'review':
            continue
        path = entry['row']['path']
        stem = os.path.splitext(entry['name'])[0]
        candidates = []
        for candidate in decision.candidates:
            candidate = dict(candidate)
            if candidate.get('source') == 'filename' and is_generic_name(stem):
                continue                                    # "Title: AUD-20240101-WA0003" is not a suggestion
            if candidate.get('source') == 'filename':       # what the person's own fixes taught
                candidate['title'] = clean_title(candidate.get('title') or '', learned['noise'])
                artist = clean_title(candidate.get('artist') or '', learned['noise']) if candidate.get('artist') else ''
                candidate['artist'] = apply_spelling(artist, learned['spelling'])
            candidates.append(candidate)
        relative = os.path.relpath(path, dest).replace(os.sep, '/')
        items.append({'path': path, 'name': entry['name'], 'reason_code': decision.reason_code, 'reason': decision.reason,
                      'candidates': candidates, 'size': entry['row']['size'],
                      'audio_url': '/api/audio?path=' + quote(path, safe=''),
                      'origin_folder': origins.get(relative, ''), 'dismissed': _path_key(path) in dismissed})
    return items


def _artist_names(server) -> list[str]:
    """Artist folders already in the organized library, read from the journal only (no tags, no cover lookups)."""
    dest = server.organizer.status().get('dest') or ''
    if not dest:
        return []
    known = server.organizer._organizer().known_outputs(dest)
    return sorted({entry['relative'].split('/')[0] for entry in known.values()
                   if entry['kind'] == 'organize' and len(entry['relative'].split('/')) >= 3})


def _path_key(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def _origin_folders(server, dest: str) -> dict:
    """{destination-relative path: the song's folder under its run's source root}. The latest run wins. Moves inside the
    library (a saved fix, an undo putting a song back in review) are not where a song came from, so they are skipped."""
    with server.organizer.database.read() as db:
        rows = db.execute("""SELECT i.relative, i.source_path, r.source_root FROM organize_items i
                             JOIN organize_runs r ON r.id=i.run_id
                             WHERE r.dest_root=? AND i.state IN ('done','skipped') ORDER BY r.created_at, i.seq""",
                          (str(dest),)).fetchall()
    return {row['relative']: _relative_folder(row['source_root'], row['source_path']) for row in rows
            if not _inside(row['source_path'], dest)}


def _relative_folder(source_root: str, source_path: str) -> str:
    try:
        folder = os.path.relpath(os.path.dirname(source_path), source_root)
    except ValueError:
        return ''
    folder = folder.replace(os.sep, '/')
    # Not a folder a person grouped songs in: the source itself, somewhere outside it, or an earlier review folder.
    if folder == '.' or folder.split('/')[0] == '..' or folder.split('/')[-1] in (REVIEW_FOLDER, *LEGACY_REVIEW_FOLDERS):
        return ''
    return folder


def _dismissed_keys(server) -> set[str]:
    stored = server.store.get_setting(DISMISSED_SETTING, [])
    if not isinstance(stored, list):
        return set()
    return {_path_key(path) for path in stored if isinstance(path, str)}


def _review_counts(items: list[dict]) -> dict:
    dismissed = sum(1 for item in items if item['dismissed'])
    return {'waiting': len(items) - dismissed, 'dismissed': dismissed}


def dismiss_review(server, payload: dict) -> tuple[int, dict]:
    """Hide songs from the waiting list (or show them again with ``undo``). Changes no file; a path not in review is ignored."""
    paths = payload.get('paths')
    if not isinstance(paths, list) or not 1 <= len(paths) <= DISMISS_LIMIT \
            or not all(isinstance(path, str) and path.strip() for path in paths):
        return 400, ec.body('paths_required')
    dest = server.organizer.status().get('dest') or ''
    if dest:
        server.organizer.migrate_review_folder(dest)
    if not dest or not server.organizer.review_roots(dest):
        return 409, ec.body('nothing_organized_yet')       # the review set is unknown: keep the saved choices untouched
    current = {_path_key(item['path']): item['path'] for item in review_items(server)}
    saved = _saved_dismissals(server)
    if payload.get('undo'):
        for path in paths:
            saved.pop(_path_key(path), None)
    else:
        for path in paths:
            key = _path_key(path)
            if key in current:                       # only songs that are waiting now can be dismissed
                saved[key] = current[key]
    # A saved choice is dropped only when its file has left review; a short or empty listing never drops one.
    roots = [_path_key(root) + os.sep for root in server.organizer.review_roots(dest)]
    kept = {key: path for key, path in saved.items()
            if os.path.isfile(path) and any(key.startswith(root) for root in roots)}
    server.store.set_setting(DISMISSED_SETTING, sorted(kept.values()))
    dismissed = sum(1 for key in current if key in kept)
    return 200, {'counts': {'waiting': len(current) - dismissed, 'dismissed': dismissed}}


def _saved_dismissals(server) -> dict:
    """{normalised path: path as saved} for every dismissal stored."""
    stored = server.store.get_setting(DISMISSED_SETTING, [])
    if not isinstance(stored, list):
        return {}
    return {_path_key(path): path for path in stored if isinstance(path, str)}


def library(server) -> dict:
    status = server.organizer.status()
    dest = status.get('dest') or ''
    if not dest:
        return {'dest': '', 'artists': [], 'review_count': 0, 'organized_count': 0}
    known = server.organizer._organizer().known_outputs(dest)
    artists: dict[str, dict[str, list]] = {}
    added: dict[str, float] = {}                       # when MeloShelf last organized into each artist
    root = Path(dest)
    with server.database.read() as db:
        embedded_paths = {row['path'] for row in db.execute('SELECT path FROM tracks WHERE embedded_art=1')}
    review = organized = 0
    for entry in sorted(known.values(), key=lambda e: e['relative'].lower()):
        parts = entry['relative'].split('/')
        if entry['kind'] != 'organize' or len(parts) < 3:
            review += 1 if entry['kind'] == 'review' else 0
            continue
        organized += 1
        added[parts[0]] = max(added.get(parts[0], 0.0), float(entry.get('created_at') or 0.0))
        artists.setdefault(parts[0], {}).setdefault(parts[1], []).append({'file': parts[-1], 'relative': entry['relative']})
    from meloshelf.application.album_covers import album_key
    pairs = [(album, name) for name, grouped in artists.items() for album in grouped]
    manual_keys = {row['key'] for row in server.covers.decisions()}
    verified = set()
    for start in range(0, len(pairs), 300):
        verified.update(pair for pair, state in server.covers.states(pairs[start:start + 300]).items()
                        if state['state'] == 'verified')
    return {'dest': dest, 'review_count': review, 'organized_count': organized,
            'artists': [{'name': name, 'added': added.get(name, 0.0),
                         'albums': [{'name': album, 'tracks': tracks, 'art': album_art(server, root, name, album, tracks,
                                                                                   embedded_paths=embedded_paths,
                                                                                   fast_embedded=(album, name) not in verified
                                                                                   and album_key(album, name) not in manual_keys)}
                                    for album, tracks in albums.items()]}
                        for name, albums in artists.items()]}


def album_art(server, root: Path, artist: str, album: str, tracks: list, *, embedded_paths: set[str] | None = None,
              fast_embedded: bool = False) -> dict:
    """How sure MeloShelf is about an album's cover. Never asks the catalogue: a listing must stay instant."""
    paths = [str(root / track['relative']) for track in tracks]
    embedded_available = any(path in embedded_paths for path in paths) if embedded_paths is not None else None
    if fast_embedded and embedded_available:
        return {'state': 'confirmed', 'source': 'embedded', 'embeddable': True}
    found = server.album_art.lookup(album, artist, paths, network=False, metadata_only=True,
                                    embedded_available=embedded_available)
    out = {'state': found['state'], 'source': found.get('source', ''), 'embeddable': bool(found.get('embeddable', False))}
    if found.get('chosen'):
        out['chosen'] = True
    if found.get('attribution'):
        a = found['attribution']
        out.update(provenance=a['provider'], source_url=a['source_url'], terms_url=a['terms_url'], license=a['license'], author=a['author'])
    return out


def art_image(server, album: str, artist: str):
    """(content type, bytes) of the cover MeloShelf currently has for this album, or None.

    The files consulted are the ones MeloShelf itself recorded under this artist and album in the destination; no part
    of the request becomes a filesystem path."""
    if not album or not artist:
        return None
    dest = server.organizer.status().get('dest') or ''
    if not dest:
        return None
    root = Path(dest)
    prefix = f'{artist}/{album}/'
    known = server.organizer._organizer().known_outputs(dest)
    paths = [str(root / entry['relative']) for entry in known.values()
             if entry['kind'] == 'organize' and entry['relative'].startswith(prefix) and entry['relative'].count('/') == 2]
    found = server.album_art.lookup(album, artist, paths, network=False)
    if found['state'] == 'missing' or found.get('content_type') not in ('image/jpeg', 'image/png'):
        return None
    return found['content_type'], found['data']


def consolidation(server, path: str, payload: dict) -> tuple[int, dict]:
    """Merge collaboration folders into canonical artist folders. Preview changes nothing; apply needs ``confirm: true``."""
    service = server.organizer
    status = service.status()
    dest = status.get('dest') or ''
    if not dest or not Path(dest).is_dir():
        return 409, ec.body('nothing_organized_yet')
    if service.busy():
        return 409, ec.body('organize_running')
    if path.endswith('/preview'):
        return 200, service.consolidation_plan(dest, scan=bool(payload.get('scan')))
    if path.endswith('/undo'):
        run_id = str(payload.get('run_id') or '')
        try:
            return 200, service.undo_consolidation(run_id)
        except KeyError:
            return 404, ec.body('consolidation_run_unknown')
    if payload.get('confirm') is not True:
        return 400, ec.body('confirmation_required')
    return 200, service.consolidate(dest, confirm=True)
