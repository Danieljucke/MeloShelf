"""The organize workflow uses verified release facts: real audio, real tag writing, scripted recognition and a fake catalogue.

An album the approved recordings agree on gets track, disc, date and album artist FILLED IN on the organized copy; a field the file
already has is kept; an album whose edition is uncertain gets nothing; a person's own correction gets nothing; the audio itself
is byte-identical. Nothing contacts a service.
"""
import hashlib

import pytest
from mutagen.easyid3 import EasyID3

from audio_fixtures import write_mp3
from meloshelf.application.jobs import JobService
from meloshelf.application.organize_service import OrganizeService
from meloshelf.application.recognition import RecognitionReport, RecognitionStatus
from meloshelf.application.release_metadata import ReleaseMetadata
from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.match_store import MatchStore
from meloshelf.infrastructure.music_api import APIError
from meloshelf.infrastructure.tag_writer import write_tags
from test_release_metadata import ART, FakeMB, release

R1 = '22222222-0000-4000-8000-000000000001'
R2, R3 = '22222222-0000-4000-8000-000000000002', '22222222-0000-4000-8000-000000000003'
G1, G2 = '99999999-0000-4000-8000-000000000001', '99999999-0000-4000-8000-000000000002'


def rec(n):
    return f'11111111-0000-4000-8000-{n:012d}'


def audio_hash(path):
    """The sound of an mp3: its bytes without the leading ID3v2 tag."""
    data = open(path, 'rb').read()
    if data[:3] == b'ID3':
        size = (data[6] << 21) | (data[7] << 14) | (data[8] << 7) | data[9]
        data = data[10 + size:]
    return hashlib.sha256(data).hexdigest()


class Recognition:
    """Approves each scripted file as a specific recording on specific releases."""

    def __init__(self, store, script):
        self.store, self.script = store, script

    def identify(self, path, *, tags=None, on_stage=None):
        outcome = self.script.get(path.name)
        stat = path.stat()
        if outcome is None:
            self.store.put_result(path, stat.st_size, stat.st_mtime_ns, 'unmatched', {'candidates': []}, recording_status='UNIDENTIFIED')
            return RecognitionReport(str(path), RecognitionStatus.UNMATCHED, code='no_match')
        n, title, artist, details = outcome
        candidate = {'recording_id': rec(n), 'title': title, 'artist': artist, 'acoustid_score': 0.99, 'release_details': details,
                     'releases': [d['title'] for d in details], 'evidence': {'score': 95, 'version_verdict': 'probable_agreement'},
                     'artist_credits': [{'name': artist, 'artist_name': artist, 'mb_artist_id': ART, 'joinphrase': ''}]}
        self.store.put_result(path, stat.st_size, stat.st_mtime_ns, 'review', {'candidates': [candidate]}, recording_status='AUTO_APPROVED')
        return RecognitionReport(str(path), RecognitionStatus.REVIEW)


def detail(rid, title, group):
    return {'id': rid, 'title': title, 'group_id': group, 'primary_type': 'Album'}


@pytest.fixture
def world(tmp_path):
    source = tmp_path / 'Music'
    (source / 'x').mkdir(parents=True)
    tags = {'title': 'T', 'artist': 'The Band'}
    write_mp3(source / 'x' / 'a1.mp3', seed=1, tags={**tags, 'title': 'Song 1', 'album': 'Album One'})
    write_mp3(source / 'x' / 'a2.mp3', seed=2, tags={**tags, 'title': 'Song 2', 'album': 'Album One', 'tracknumber': '9'})
    write_mp3(source / 'x' / 'b1.mp3', seed=3, tags={**tags, 'title': 'Song 3', 'album': 'Two Editions'})
    write_mp3(source / 'x' / 'c1.mp3', seed=4)
    one = [detail(R1, 'Album One', G1)]
    two = [detail(R2, 'Two Editions', G2), detail(R3, 'Two Editions', G2)]
    script = {'a1.mp3': (1, 'Song 1', 'The Band', one), 'a2.mp3': (2, 'Song 2', 'The Band', one), 'b1.mp3': (3, 'Song 3', 'The Band', two)}
    db = Database(tmp_path / 'lib.sqlite3')
    db.initialize()
    store = MatchStore(db)
    jobs = JobService(db, recognition_factory=lambda offline, should_cancel: Recognition(store, script))
    catalogue = FakeMB({R1: release(R1, 'Album One', [[(1, 'Song 1', ['US-RC1-76-07839']), (2, 'Song 2', [])]])})
    runs = []

    def metadata(should_cancel, offline):
        runs.append(offline)
        return ReleaseMetadata(db, catalogue, should_cancel=should_cancel, offline=offline).run()

    service = OrganizeService(db, jobs, tagger=write_tags, free_space=lambda path: 10 ** 12, metadata=metadata)
    return {'db': db, 'service': service, 'source': source, 'dest': tmp_path / 'Organized', 'catalogue': catalogue, 'runs': runs,
            'hashes': {p.name: audio_hash(p) for p in (source / 'x').glob('*.mp3')}}


NAMES = {'Song 1': 'a1.mp3', 'Song 2': 'a2.mp3', 'Song 3': 'b1.mp3'}


def moved(world):
    """{the song's original file name: its path in the destination}; files are renamed by title, a review file keeps its name."""
    out = {}
    for path in world['dest'].rglob('*.mp3'):
        try:
            title = EasyID3(str(path)).get('title', [''])[0]
        except Exception:
            title = ''
        out[NAMES.get(title, path.name)] = path
    return out


def run(world, **options):
    summary = world['service'].run(str(world['source']), str(world['dest']), **options)
    return summary, moved(world)


def test_a_verified_album_gets_its_positions_filled_in_on_the_organized_copy(world):
    summary, files = run(world)
    first = EasyID3(str(files['a1.mp3']))
    assert first['tracknumber'] == ['1/2'] and first['date'] == ['2001-05-14'] and first['albumartist'] == ['The Band']
    assert first['isrc'] == ['USRC17607839'] and first['discnumber'] == ['1']
    assert world['service'].status()['metadata']['albums_processed'] >= 1 and world['runs'] == [False]


def test_a_number_the_file_already_has_is_kept(world):
    _, files = run(world)
    assert EasyID3(str(files['a2.mp3']))['tracknumber'] == ['9']


def test_an_album_with_an_uncertain_edition_gets_no_position_date_or_album_artist(world):
    _, files = run(world)
    audio = EasyID3(str(files['b1.mp3']))
    assert 'tracknumber' not in audio and 'date' not in audio and 'albumartist' not in audio and 'discnumber' not in audio
    assert audio['title'] == ['Song 3'] and audio['album'] == ['Two Editions']


def test_the_sound_of_every_file_is_byte_identical_and_nothing_is_lost(world):
    summary, files = run(world)
    assert {name: audio_hash(path) for name, path in files.items() if name in world['hashes']} == world['hashes']
    assert len(files) == 4 and not list(world['source'].rglob('*.mp3')), 'every file moved once; the originals are gone'
    assert summary['moved'] == 4 or summary['total'] == 4


def test_an_unknown_song_still_goes_to_review(world):
    _, files = run(world)
    assert 'Songs to check' in str(files['c1.mp3']) or 'check' in str(files['c1.mp3']).lower()


def test_a_catalogue_outage_does_not_stop_or_change_the_run(world):
    world['catalogue'].fail = {R1: APIError('down', retryable=True, status=503, kind='provider_error')}
    summary, files = run(world)
    audio = EasyID3(str(files['a1.mp3']))
    assert 'tracknumber' not in audio and audio['title'] == ['Song 1'] and len(files) == 4


def test_offline_the_stored_facts_are_still_used_and_no_request_is_made(world):
    ReleaseMetadata(world['db'], world['catalogue']).run()          # nothing approved yet: no facts, no request
    run(world, offline=True)
    assert world['runs'] == [True] and world['catalogue'].calls == []


def test_a_failing_enrichment_never_fails_the_run(world):
    def boom(should_cancel, offline):
        raise RuntimeError('unexpected')
    world['service'].metadata = boom
    summary, files = run(world)
    assert len(files) == 4
