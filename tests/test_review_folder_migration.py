"""The review folder is named "Songs to check"; a library that still has the old folder is migrated safely.

Real temporary audio, a real isolated database and the real journaled engine. A stop at any point must recover on the
next call: the folder rename and the journal rewrite are each idempotent, and nothing is lost or duplicated.
"""
import os

from audio_fixtures import write_mp3
from meloshelf.application.organize_service import OrganizeService
from meloshelf.domain.organize import LEGACY_REVIEW_FOLDERS, REVIEW_FOLDER
from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.match_store import MatchStore
from meloshelf.infrastructure.organizer import Organizer, WorkItem

DISMISSED = 'review_dismissed'


def build(tmp_path):
    db = Database(tmp_path / 'lib.sqlite3')
    db.initialize()
    source, dest = tmp_path / 'Music', tmp_path / 'Organized'
    source.mkdir()
    dest.mkdir()
    return {'db': db, 'source': source, 'dest': dest, 'service': OrganizeService(db, None), 'store': MatchStore(db)}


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


def test_legacy_folder_is_renamed_and_rows_follow(tmp_path):
    world = build(tmp_path)
    legacy = 'À vérifier'                                  # the one test that names the old folder literally
    assert LEGACY_REVIEW_FOLDERS == (legacy,)
    organizer = journal_review(world, legacy, ['0043.mp3', '0044.mp3'])
    assert len(organizer.known_outputs(str(world['dest']))) == 2

    assert world['service'].migrate_review_folder(str(world['dest'])) == 'renamed'

    assert (world['dest'] / REVIEW_FOLDER / '0043.mp3').is_file()
    assert not (world['dest'] / legacy).exists()
    assert journal_relatives(world) == [f'{REVIEW_FOLDER}/0043.mp3', f'{REVIEW_FOLDER}/0044.mp3']
    assert len(Organizer(world['db']).known_outputs(str(world['dest']))) == 2, 'every file is still known to the journal'
    assert world['service'].migrate_review_folder(str(world['dest'])) == 'already', 'a second call changes nothing'


def test_stop_between_rename_and_rows_recovers_on_next_call(tmp_path):
    world = build(tmp_path)
    legacy = LEGACY_REVIEW_FOLDERS[0]
    journal_review(world, legacy, ['0043.mp3'])
    os.rename(world['dest'] / legacy, world['dest'] / REVIEW_FOLDER)      # the stop: renamed, rows still legacy

    assert world['service'].migrate_review_folder(str(world['dest'])) == 'already'

    assert journal_relatives(world) == [f'{REVIEW_FOLDER}/0043.mp3']
    assert len(Organizer(world['db']).known_outputs(str(world['dest']))) == 1


def test_both_folders_present_lists_files_from_both_and_moves_nothing(tmp_path):
    world = build(tmp_path)
    legacy = LEGACY_REVIEW_FOLDERS[0]
    journal_review(world, legacy, ['0043.mp3'])
    (world['dest'] / REVIEW_FOLDER).mkdir()
    write_mp3(world['dest'] / REVIEW_FOLDER / 'Other.mp3', seed=99)

    assert world['service'].migrate_review_folder(str(world['dest'])) == 'both_present'

    assert (world['dest'] / legacy / '0043.mp3').is_file()
    assert (world['dest'] / REVIEW_FOLDER / 'Other.mp3').is_file()
    assert journal_relatives(world) == [f'{legacy}/0043.mp3'], 'the journal is left as it was'
    listed = world['service'].review_roots(str(world['dest']))
    assert sorted(os.path.basename(root) for root in listed) == sorted([legacy, REVIEW_FOLDER])


def test_new_runs_send_unidentified_files_to_songs_to_check(tmp_path):
    assert REVIEW_FOLDER == 'Songs to check'
    world = build(tmp_path)
    assert world['service'].review_root(str(world['dest'])) == os.path.join(str(world['dest']), 'Songs to check')


def test_dismissed_choices_follow_the_rename(tmp_path):
    world = build(tmp_path)
    legacy = LEGACY_REVIEW_FOLDERS[0]
    journal_review(world, legacy, ['0043.mp3', '0044.mp3'])
    kept = str(world['dest'] / legacy / '0043.mp3')
    world['store'].set_setting(DISMISSED, [kept])

    assert world['service'].migrate_review_folder(str(world['dest'])) == 'renamed'

    assert world['store'].get_setting(DISMISSED, []) == [str(world['dest'] / REVIEW_FOLDER / '0043.mp3')]
