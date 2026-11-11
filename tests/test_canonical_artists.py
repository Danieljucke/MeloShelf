"""One canonical entry per primary artist: in the Artists view, in the artist profile and in the destination folders."""
import os

import pytest
from mutagen.easyid3 import EasyID3

from audio_fixtures import write_mp3
from meloshelf.application.jobs import JobService
from meloshelf.application.organize_service import OrganizeService
from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.match_store import MatchStore
from meloshelf.infrastructure.repository import LibraryRepository
from meloshelf.infrastructure.tag_writer import write_tags
from test_organize_service import ScriptedRecognition

KYGO = ['Kygo', 'Kygo, Selena Gomez', 'Kygo, John Legend', 'Kygo, Conrad Sewell', 'Kygo, Donna Summer', 'Kygo & Tina Turner']
LECRAE = ['Lecrae', 'Lecrae & Andy Mineo', 'Lecrae Feat. E-40']


def listing(folder):
    return sorted(str(p.relative_to(folder)).replace(os.sep, '/') for p in folder.rglob('*') if p.is_file())


@pytest.fixture
def lab(tmp_path):
    db = Database(tmp_path / 'lib.sqlite3')
    db.initialize()
    recognition = ScriptedRecognition(MatchStore(db), {})
    jobs = JobService(db, recognition_factory=lambda offline, should_cancel: recognition)
    service = OrganizeService(db, jobs, tagger=write_tags, free_space=lambda path: 10**12)
    source = tmp_path / 'Music'
    seed = 0
    for credit in KYGO:
        seed += 1
        write_mp3(source / 'kygo' / f'k{seed}.mp3', seed=seed, tags={'title': f'Wave Rider {seed}', 'artist': credit,
                                                                  'album': 'Cloud Nine' if seed % 2 else 'Golden Hour', 'tracknumber': str(seed)})
    for credit in LECRAE:
        seed += 1
        write_mp3(source / 'lecrae' / f'l{seed}.mp3', seed=seed, tags={'title': f'Anomaly Song {seed}', 'artist': credit,
                                                                     'album': 'Anomaly', 'tracknumber': str(seed)})
    write_mp3(source / 'misc' / 'simon.mp3', seed=90, tags={'title': 'Bridge Over Water', 'artist': 'Simon & Garfunkel', 'album': 'Bookends', 'tracknumber': '1'})
    service.scan_only = None
    return {'db': db, 'service': service, 'jobs': jobs, 'source': source, 'dest': tmp_path / 'Organized', 'tmp': tmp_path}


def scan(lab):
    lab['jobs'].wait(lab['jobs'].start_scan(str(lab['source']))['job_id'], 60)


def test_the_destination_has_one_folder_per_primary_artist_and_credits_are_preserved(lab):
    summary = lab['service'].run(str(lab['source']), str(lab['dest']))
    assert summary['moved'] == 10 and summary['failed'] == 0
    folders = sorted({f.split('/')[0] for f in listing(lab['dest'])})
    assert folders == ['Kygo', 'Lecrae', 'Simon & Garfunkel'], folders
    kygo = [p for p in (lab['dest'] / 'Kygo').rglob('*.mp3')]
    assert len(kygo) == 6
    credits = {EasyID3(p)['artist'][0] for p in kygo}
    assert credits == set(KYGO), 'the complete original credit stays in every file'
    assert not os.listdir(lab['source'] / 'kygo') if (lab['source'] / 'kygo').exists() else True


def test_the_artists_view_shows_one_kygo_and_one_lecrae(lab):
    scan(lab)
    artists, total = LibraryRepository(lab['db']).artist_identities(query='')
    names = {a['name']: a for a in artists}
    assert set(names) >= {'Kygo', 'Lecrae', 'Selena Gomez', 'Andy Mineo'}
    kygo = [a for a in artists if a['name'].casefold().startswith('kygo')]
    assert [a['name'] for a in kygo] == ['Kygo'], 'one profile, not one per collaboration string'
    assert names['Kygo']['tracks'] == 6 and names['Kygo']['albums'] == 2
    assert names['Lecrae']['tracks'] == 3
    found, _ = LibraryRepository(lab['db']).artist_identities(query='Kygo')
    assert [a['name'] for a in found] == ['Kygo']
    assert names['Selena Gomez']['tracks'] == 0 and names['Selena Gomez']['featured_tracks'] == 1, 'a collaboration is not a new primary'


def test_a_group_name_is_one_artist_and_stays_whole(lab):
    scan(lab)
    artists, _ = LibraryRepository(lab['db']).artist_identities(query='Simon')
    assert [a['name'] for a in artists] == ['Simon & Garfunkel']
    assert not any(a['name'] == 'Garfunkel' for a in LibraryRepository(lab['db']).artist_identities()[0])


def test_collaboration_names_that_are_primary_elsewhere_keep_their_own_profile(lab):
    write_mp3(lab['source'] / 'misc' / 'tina.mp3', seed=95, tags={'title': 'Simply Better', 'artist': 'Tina Turner', 'album': 'Private Dancer', 'tracknumber': '1'})
    scan(lab)
    names = {a['name']: a for a in LibraryRepository(lab['db']).artist_identities()[0]}
    assert names['Tina Turner']['tracks'] == 1 and names['Tina Turner']['featured_tracks'] == 1
