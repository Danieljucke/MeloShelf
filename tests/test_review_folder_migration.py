"""The review folder is named "Songs to check"; a library that still has the old folder is migrated safely.

Real temporary audio, a real isolated database and the real journaled engine. A stop at any point must recover on the
next call: the folder rename and the rewrite of every saved path are each idempotent, and nothing is lost or duplicated.
"""
import os
import shutil
import sqlite3
from types import SimpleNamespace

from audio_fixtures import write_mp3
from meloshelf.application import organize_api
from meloshelf.application import organize_service as service_module
from meloshelf.application.jobs import JobService
from meloshelf.application.organize_service import OrganizeService
from meloshelf.domain.organize import LEGACY_REVIEW_FOLDERS, REVIEW_FOLDER
from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.match_store import MatchStore
from meloshelf.infrastructure.organizer import Organizer, WorkItem
from meloshelf.infrastructure.path_registry import rekey_folder, rekey_json_setting
from meloshelf.infrastructure.tag_writer import write_tags
from meloshelf.infrastructure.tags import read_tags
from test_organize_service import ScriptedRecognition

DISMISSED = 'review_dismissed'
NAMES = [f'r{i}.mp3' for i in range(1, 8)]
LEGACY = 'À vérifier'                                  # the one place this file names the old folder literally


class FakeArt:
    def lookup(self, *args, **kwargs):
        return {'state': 'missing'}


def build(tmp_path):
    """Seven real files organized by a real run: all seven wait in the review folder."""
    db = Database(tmp_path / 'lib.sqlite3')
    db.initialize()
    source, dest = tmp_path / 'Music', tmp_path / 'Organized'
    for i, name in enumerate(NAMES):
        write_mp3(source / name, seed=40 + i)
    recognition = ScriptedRecognition(MatchStore(db), {})
    jobs = JobService(db, recognition_factory=lambda offline, should_cancel: recognition)
    service = OrganizeService(db, jobs, free_space=lambda path: 10**12)
    assert service.run(str(source), str(dest))['review'] == 7
    server = SimpleNamespace(organizer=service, store=MatchStore(db), album_art=FakeArt())
    return {'db': db, 'source': source, 'dest': dest, 'service': service, 'server': server, 'store': MatchStore(db)}


def bare_library(tmp_path):
    """An empty database and two folders, for tests that journal files themselves."""
    db = Database(tmp_path / 'lib.sqlite3')
    db.initialize()
    source, dest = tmp_path / 'src', tmp_path / 'dst'
    source.mkdir()
    dest.mkdir()
    return {'db': db, 'source': source, 'dest': dest}


def make_legacy(db, dest):
    """Turn a library organized under the current name into what an older build left behind: the folder and every
    saved path under its French name."""
    current, legacy = str(dest / REVIEW_FOLDER), str(dest / LEGACY)
    with db.write() as conn:
        rekey_folder(conn, current, legacy)
        rekey_json_setting(conn, DISMISSED, current, legacy)
        conn.execute("UPDATE organize_items SET relative = ? || substr(relative, ?) WHERE substr(relative,1,?) = ?",
                     (LEGACY + '/', len(REVIEW_FOLDER) + 2, len(REVIEW_FOLDER) + 1, REVIEW_FOLDER + '/'))
    os.rename(current, legacy)


def journal_review(world, folder, names):
    """Organize unidentified files into ``folder`` through the real engine, so the journal and the disk agree."""
    work = []
    for seed, name in enumerate(names, start=1):
        path = write_mp3(world['source'] / name, seed=seed)
        work.append(WorkItem(source=str(path), relative=f'{folder}/{name}', kind='review'))
    organizer = Organizer(world['db'], free_space=lambda path: 10**12)
    run_id = organizer.create_run(str(world['source']), str(world['dest']), work)
    assert organizer.execute(run_id) == 'completed'
    return organizer


def journal_relatives(world):
    with world['db'].read() as db:
        return sorted(row['relative'] for row in db.execute('SELECT relative FROM organize_items'))


def count(db, sql, arg):
    with db.read() as conn:
        return conn.execute(sql, (arg,)).fetchone()['n']


def listing(server):
    """The review list without the fields that carry the folder's spelling."""
    return [{k: v for k, v in item.items() if k not in ('path', 'audio_url')} for item in organize_api.review_items(server)]


def test_legacy_folder_is_renamed_and_rows_follow(tmp_path):
    world = bare_library(tmp_path)
    organizer = journal_review(world, LEGACY, ['0043.mp3', '0044.mp3'])
    assert len(organizer.known_outputs(str(world['dest']))) == 2
    service = OrganizeService(world['db'], None)

    assert service.migrate_review_folder(str(world['dest'])) == 'renamed'

    assert (world['dest'] / REVIEW_FOLDER / '0043.mp3').is_file()
    assert not (world['dest'] / LEGACY).exists()
    assert journal_relatives(world) == [f'{REVIEW_FOLDER}/0043.mp3', f'{REVIEW_FOLDER}/0044.mp3']
    assert len(Organizer(world['db']).known_outputs(str(world['dest']))) == 2, 'every file is still known to the journal'
    assert service.migrate_review_folder(str(world['dest'])) == 'already', 'a second call changes nothing'


def test_stop_between_rename_and_rows_recovers_on_next_call(tmp_path):
    world = bare_library(tmp_path)
    journal_review(world, LEGACY, ['0043.mp3'])
    os.rename(world['dest'] / LEGACY, world['dest'] / REVIEW_FOLDER)      # the stop: renamed, rows still legacy

    assert OrganizeService(world['db'], None).migrate_review_folder(str(world['dest'])) == 'already'

    assert journal_relatives(world) == [f'{REVIEW_FOLDER}/0043.mp3']
    assert len(Organizer(world['db']).known_outputs(str(world['dest']))) == 1


def test_both_folders_present_lists_files_from_both_and_moves_nothing(tmp_path):
    world = bare_library(tmp_path)
    journal_review(world, LEGACY, ['0043.mp3'])
    (world['dest'] / REVIEW_FOLDER).mkdir()
    write_mp3(world['dest'] / REVIEW_FOLDER / 'Other.mp3', seed=99)
    service = OrganizeService(world['db'], None)

    assert service.migrate_review_folder(str(world['dest'])) == 'both_present'

    assert (world['dest'] / LEGACY / '0043.mp3').is_file()
    assert (world['dest'] / REVIEW_FOLDER / 'Other.mp3').is_file()
    assert journal_relatives(world) == [f'{LEGACY}/0043.mp3'], 'the journal is left as it was'
    listed = service.review_roots(str(world['dest']))
    assert sorted(os.path.basename(root) for root in listed) == sorted([LEGACY, REVIEW_FOLDER])


def test_new_runs_send_unidentified_files_to_songs_to_check(tmp_path):
    assert REVIEW_FOLDER == 'Songs to check'
    assert LEGACY_REVIEW_FOLDERS == (LEGACY,)
    world = build(tmp_path)
    assert world['service'].review_root(str(world['dest'])) == os.path.join(str(world['dest']), 'Songs to check')


def test_dismissed_choices_follow_the_rename(tmp_path):
    world = bare_library(tmp_path)
    journal_review(world, LEGACY, ['0043.mp3', '0044.mp3'])
    MatchStore(world['db']).set_setting(DISMISSED, [str(world['dest'] / LEGACY / '0043.mp3')])

    assert OrganizeService(world['db'], None).migrate_review_folder(str(world['dest'])) == 'renamed'

    assert MatchStore(world['db']).get_setting(DISMISSED, []) == [str(world['dest'] / REVIEW_FOLDER / '0043.mp3')]


def test_review_list_is_the_same_before_and_after_migration_without_a_rescan(tmp_path, monkeypatch):
    world = build(tmp_path)
    fresh = listing(world['server'])
    assert len(fresh) == 7
    assert count(world['db'], 'SELECT COUNT(*) AS n FROM match_results WHERE path LIKE ?', f'%{REVIEW_FOLDER}%') == 7,         'every waiting file carries its recognition result'
    make_legacy(world['db'], world['dest'])
    assert count(world['db'], 'SELECT COUNT(*) AS n FROM tracks WHERE path LIKE ?', f'%{LEGACY}%') == 7

    def refuse(source, target):
        raise PermissionError('the folder is open elsewhere')
    monkeypatch.setattr(os, 'rename', refuse)
    before = listing(world['server'])                       # the rename is refused: the old name is still listed
    monkeypatch.undo()
    after = listing(world['server'])                        # the next call completes the migration

    assert before == fresh and after == fresh
    assert (world['dest'] / REVIEW_FOLDER).is_dir() and not (world['dest'] / LEGACY).exists()
    assert count(world['db'], 'SELECT COUNT(*) AS n FROM tracks WHERE path LIKE ?', f'%{LEGACY}%') == 0
    assert count(world['db'], 'SELECT COUNT(*) AS n FROM match_results WHERE path LIKE ?', f'%{LEGACY}%') == 0


def test_a_refused_rename_is_blocked_and_the_next_call_completes_it(tmp_path, monkeypatch):
    world = build(tmp_path)
    make_legacy(world['db'], world['dest'])
    service = world['service']

    def refuse(source, target):
        raise PermissionError('in use')
    monkeypatch.setattr(os, 'rename', refuse)
    assert service.migrate_review_folder(str(world['dest'])) == 'blocked'
    assert len(listing(world['server'])) == 7, 'the list still reads the old folder'
    assert organize_api.post(world['server'], '/api/organize/review/dismiss',
                             {'paths': [str(world['dest'] / LEGACY / 'r1.mp3')]})[0] == 200
    monkeypatch.undo()

    assert service.migrate_review_folder(str(world['dest'])) == 'renamed'
    assert len(listing(world['server'])) == 7
    assert world['store'].get_setting(DISMISSED, []) == [str(world['dest'] / REVIEW_FOLDER / 'r1.mp3')]


def test_dismissals_made_before_and_after_migration_all_survive_later_dismissals(tmp_path):
    world = build(tmp_path)
    review = world['dest'] / REVIEW_FOLDER
    assert organize_api.post(world['server'], '/api/organize/review/dismiss',
                             {'paths': [str(review / 'r1.mp3')]})[0] == 200
    make_legacy(world['db'], world['dest'])
    assert listing(world['server'])                                              # migrates the folder
    assert organize_api.post(world['server'], '/api/organize/review/dismiss',
                             {'paths': [str(review / 'r2.mp3')]})[0] == 200
    assert organize_api.post(world['server'], '/api/organize/review/dismiss',
                             {'paths': [str(review / 'r3.mp3')]})[0] == 200
    saved = sorted(world['store'].get_setting(DISMISSED, []))
    assert saved == sorted(str(review / name) for name in ('r1.mp3', 'r2.mp3', 'r3.mp3'))
    _, body = organize_api.get(world['server'], '/api/organize/review', {})
    assert body['counts'] == {'waiting': 4, 'dismissed': 3}


def test_undo_after_the_rename_puts_each_file_back_under_the_new_name(tmp_path):
    from test_review_undo import build_world
    world = build_world(tmp_path, tagger=write_tags)
    make_legacy(world['db'], world['dest'])
    started = world['service'].start_review([{'path': str(world['dest'] / LEGACY / 'r1.mp3'), 'title': 'First Song',
                                              'artist': 'Artist One', 'album': 'Album One'}])
    assert started['started'] is True
    world['service']._thread.join(60)
    batch = started['batch_id']
    assert world['service'].migrate_review_folder(str(world['dest'])) == 'renamed'

    assert world['service'].undo_review(batch) == {'moved_back': 1, 'failed': 0, 'tags_kept': 0}

    back = world['dest'] / REVIEW_FOLDER / 'r1.mp3'
    assert back.is_file() and not (world['dest'] / LEGACY).exists()
    tags = read_tags(back)
    assert tags.get('title', '') == '' and tags.get('artist', '') == '' and tags.get('album', '') == ''
    waiting = [e for e in world['service'].decisions(str(world['dest'] / REVIEW_FOLDER)) if e['name'] == 'r1.mp3']
    assert len(waiting) == 1 and waiting[0]['decision'].status == 'review'


def test_a_fresh_scan_of_the_new_folder_then_the_legacy_removal_migrates_cleanly(tmp_path):
    """Both names were in use: the scan indexed the new folder, the old one was deleted. The migration must not fail on the
    records that now exist under both spellings, and the list must read the new folder."""
    world = build(tmp_path)
    make_legacy(world['db'], world['dest'])
    legacy, current = world['dest'] / LEGACY, world['dest'] / REVIEW_FOLDER
    current.mkdir()
    for name in NAMES:
        shutil.copy2(legacy / name, current / name)
    job = world['service'].jobs.start_scan(str(current))
    assert world['service'].jobs.wait(job['job_id'], 120), 'the scan finished'
    shutil.rmtree(legacy)

    assert world['service'].migrate_review_folder(str(world['dest'])) == 'already'

    assert len(listing(world['server'])) == 7
    assert count(world['db'], 'SELECT COUNT(*) AS n FROM tracks WHERE path LIKE ?', f'%{LEGACY}%') == 0
    assert count(world['db'], "SELECT COUNT(*) AS n FROM file_instances WHERE path LIKE ? AND state='present'",
                 f'%{LEGACY}%') == 0
    with world['db'].read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM file_instances WHERE state='superseded'").fetchone()[0] >= 7


def test_a_review_listing_of_a_current_library_writes_nothing_once_it_is_checked(tmp_path, monkeypatch):
    world = build(tmp_path)
    organize_api.get(world['server'], '/api/organize/review', {})               # the first check records the migration
    writes = []
    real_write = world['db'].write

    def spy(*args, **kwargs):
        writes.append(1)
        return real_write(*args, **kwargs)
    monkeypatch.setattr(world['db'], 'write', spy)

    status, body = organize_api.get(world['server'], '/api/organize/review', {})

    assert status == 200 and body['counts']['waiting'] == 7
    assert writes == [], 'a checked library is listed without opening a write transaction'


def test_a_database_error_during_the_rewrite_is_blocked_and_the_next_call_retries(tmp_path, monkeypatch):
    world = build(tmp_path)
    make_legacy(world['db'], world['dest'])

    def broken(connection, old_root, new_root):
        raise sqlite3.OperationalError('database is locked')
    monkeypatch.setattr(service_module, 'rekey_folder', broken)
    assert world['service'].migrate_review_folder(str(world['dest'])) == 'blocked'
    assert isinstance(listing(world['server']), list), 'the list still answers'

    monkeypatch.undo()
    assert world['service'].migrate_review_folder(str(world['dest'])) == 'already'
    assert len(listing(world['server'])) == 7

def test_a_legacy_dismissal_alone_is_moved_by_the_next_dismiss(tmp_path):
    """The only legacy record is a dismissed choice. The migration must still rewrite it, so a later dismissal keeps it."""
    world = build(tmp_path)
    review = world['dest'] / REVIEW_FOLDER
    world['store'].set_setting(DISMISSED, [str(world['dest'] / LEGACY / 'r1.mp3')])

    assert listing(world['server'])                                              # migrates: the setting is the only legacy record
    assert world['store'].get_setting(DISMISSED, []) == [str(review / 'r1.mp3')]
    assert organize_api.post(world['server'], '/api/organize/review/dismiss',
                             {'paths': [str(review / 'r2.mp3')]})[0] == 200
    assert sorted(world['store'].get_setting(DISMISSED, [])) == sorted(str(review / n) for n in ('r1.mp3', 'r2.mp3'))


def test_a_finished_migration_is_not_checked_again_until_a_legacy_folder_reappears(tmp_path, monkeypatch):
    world = build(tmp_path)
    make_legacy(world['db'], world['dest'])
    assert len(listing(world['server'])) == 7                                    # the migration finishes here

    probes, writes = [], []
    real_probe = world['service']._legacy_work_pending
    real_write = world['db'].write
    monkeypatch.setattr(world['service'], '_legacy_work_pending', lambda root: probes.append(root) or real_probe(root))
    monkeypatch.setattr(world['db'], 'write', lambda *a, **k: writes.append(1) or real_write(*a, **k))

    assert len(listing(world['server'])) == 7
    assert len(listing(world['server'])) == 7
    assert probes == [], 'a finished migration runs no probe query'
    assert writes == [], 'and opens no write transaction'
    monkeypatch.undo()

    make_legacy(world['db'], world['dest'])                                      # the old folder reappears
    assert len(listing(world['server'])) == 7
    assert (world['dest'] / REVIEW_FOLDER).is_dir() and not (world['dest'] / LEGACY).exists()
    with world['db'].read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM tracks WHERE path LIKE ?", (f'%{LEGACY}%',)).fetchone()[0] == 0
