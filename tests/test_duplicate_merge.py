"""No names, containers or approximate acoustic evidence authorize replacing audio."""
import shutil
import struct

import pytest

from audio_fixtures import write_mp3
from meloshelf.application.duplicate_merge import DuplicateEvidence
from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.organizer import Organizer, WorkItem, DestinationError


@pytest.fixture
def world(tmp_path):
    db = Database(tmp_path / 'profile' / 'library.sqlite3')
    db.initialize()
    source, dest = tmp_path / 'Source', tmp_path / 'Destination'
    source.mkdir()
    dest.mkdir()
    return db, source, dest


def song(path, album='Album', seed=1, title='Song'):
    return write_mp3(path, seed=seed, tags={'title': title, 'artist': 'Artist', 'album': album})


def test_exact_duplicate_is_retained_at_source_and_cache_is_reused(world):
    db, source, dest = world
    incoming = song(source / 'incoming.mp3')
    existing = dest / 'different-name.mp3'
    shutil.copy2(incoming, existing)
    evidence = DuplicateEvidence(db, ffmpeg='')
    plan = evidence.plan(source, dest)
    assert plan['skips'][str(incoming)]['path'] == str(existing)
    assert plan['comparisons'][0]['evidence'] == 'exact_file'
    again = DuplicateEvidence(db, ffmpeg='')
    again.plan(source, dest)
    assert again.stats == {'cache_hits': 2, 'hash_reads': 0, 'audio_reads': 0}
    engine = Organizer(db, mode='move')
    run = engine.create_run(str(source), str(dest), [WorkItem(str(incoming), 'unused.mp3',
                                                           duplicate=plan['skips'][str(incoming)])])
    engine.execute(run)
    assert incoming.exists() and existing.exists() and not (dest / 'unused.mp3').exists()
    assert engine.items(run)[0]['reason'] == 'duplicate_source_retained'


def test_destination_internal_duplicates_are_separate_and_never_cleaned(world):
    db, source, dest = world
    song(dest / 'one.mp3')
    shutil.copy2(dest / 'one.mp3', dest / 'two.mp3')
    plan = DuplicateEvidence(db, ffmpeg='').plan(source, dest)
    assert len(plan['destination_internal']) == 1 and not plan['skips']
    assert len(list(dest.iterdir())) == 2


def record(album, digest, pcm='pcm', title='Song', fmt='flac'):
    return {'tags': {'title': title, 'artist': 'Artist', 'album': album}, 'sha256': digest,
            'audio_sha256': pcm, 'sample_rate': 44100, 'channels': 2, 'format': fmt}


def test_cross_album_occurrences_are_preserved_even_for_identical_audio():
    result = DuplicateEvidence.compare(record('Album', 'a'), record('Deluxe', 'b'))
    assert result['evidence'] == 'identical_audio'
    assert result['action'] == 'keep_both'


def test_distinct_album_folders_are_preserved_when_embedded_tags_are_identical(world):
    db, source, dest = world
    original = song(source / 'Deluxe' / 'one.mp3')
    existing = dest / 'Album' / 'one.mp3'
    existing.parent.mkdir()
    shutil.copy2(original, existing)
    result = DuplicateEvidence(db, ffmpeg='').plan(source, dest)
    assert result['comparisons'][0]['evidence'] == 'exact_file'
    assert result['comparisons'][0]['action'] == 'keep_both'
    assert not result['skips']


@pytest.mark.parametrize('variant', ['Clean', 'Radio Edit', 'Instrumental', 'Acoustic', 'Remastered',
                                  'Sped Up', 'Live', 'Remix'])
def test_actual_recording_variants_are_not_equated_by_metadata(variant):
    result = DuplicateEvidence.compare(record('Album', 'a', pcm='original'),
                                       record('Album', 'b', pcm=variant))
    assert result['evidence'] == 'possible' and result['action'] == 'keep_both'


def test_fake_lossless_or_bitrate_does_not_authorize_replacement():
    a, b = record('Album', 'a', pcm='lossy', fmt='mp3'), record('Album', 'b', pcm='transcode')
    b.update(bitrate=1411000, size=99999999)
    result = DuplicateEvidence.compare(a, b)
    assert result['recommendation'] == 'review' and result['action'] == 'keep_both'


def test_stale_source_or_destination_refuses_skip_before_any_move(world):
    db, source, dest = world
    incoming = song(source / 'one.mp3')
    existing = dest / 'one.mp3'
    shutil.copy2(incoming, existing)
    plan = DuplicateEvidence(db, ffmpeg='').plan(source, dest)
    existing.write_bytes(b'changed')
    with pytest.raises(DestinationError, match='changed'):
        Organizer(db, mode='move').create_run(str(source), str(dest), [
            WorkItem(str(incoming), 'out.mp3', duplicate=plan['skips'][str(incoming)])])
    assert incoming.exists() and existing.read_bytes() == b'changed'


def test_incoming_duplicate_comparisons_do_not_form_transitive_clusters(world):
    db, source, dest = world
    song(source / 'a.mp3')
    shutil.copy2(source / 'a.mp3', source / 'b.mp3')
    shutil.copy2(source / 'a.mp3', source / 'c.mp3')
    plan = DuplicateEvidence(db, ffmpeg='').plan(source, dest)
    assert len(plan['skips']) == 2
    assert {v['path'] for v in plan['skips'].values()} == {str(source / 'a.mp3')}


def test_empty_db_indexes_existing_destination_and_repeat_merge_is_idempotent(world, monkeypatch):
    from meloshelf.application.jobs import JobService
    from meloshelf.application.organize_service import OrganizeService
    import meloshelf.application.duplicate_merge as module
    db, source, dest = world
    incoming = song(source / 'one.mp3')
    existing = dest / 'Artist' / 'Album' / 'Song.mp3'
    existing.parent.mkdir(parents=True)
    shutil.copy2(incoming, existing)
    before = existing.read_bytes()
    real = module.DuplicateEvidence
    monkeypatch.setattr(module, 'DuplicateEvidence', lambda database: real(database, ffmpeg=''))
    jobs = JobService(db)
    service = OrganizeService(db, jobs, mode='move')
    assert service.start(str(source), str(dest), merge=True)['code'] == 'item_changed'
    preview = service.preview(str(source), str(dest), scan=True, merge=True)
    assert preview['merge']['existing_files'] == 1
    assert not preview['moves'] and len(preview['merge']['skips']) == 1
    with db.read() as connection:
        assert connection.execute('SELECT 1 FROM tracks WHERE path=?', (str(existing),)).fetchone()
    for _ in range(2):
        result = service.run(str(source), str(dest), offline=True, merge=True)
        assert result['moved'] == 0 and result['sources_removed'] == 0
        assert result['duplicate_sources_retained'] == [str(incoming)]
    assert incoming.exists() and existing.read_bytes() == before
    assert len(list(dest.rglob('*.mp3'))) == 1


def test_manual_album_occurrence_is_not_skipped_using_old_file_tags(world, monkeypatch):
    from meloshelf.application.jobs import JobService
    from meloshelf.application.organize_service import OrganizeService
    import meloshelf.application.duplicate_merge as module
    db, source, dest = world
    incoming = song(source / 'one.mp3')
    shutil.copy2(incoming, dest / 'existing.mp3')
    real = module.DuplicateEvidence
    monkeypatch.setattr(module, 'DuplicateEvidence', lambda database: real(database, ffmpeg=''))
    service = OrganizeService(db, JobService(db), mode='move')
    service.preview(str(source), str(dest), scan=True, merge=True)
    service.resolve(str(incoming), title='My title', artist='My artist', album='My album occurrence')
    result = service.run(str(source), str(dest), offline=True, merge=True)
    assert not result['duplicate_sources_retained']
    assert result['moved'] == 1
    assert (dest / 'existing.mp3').exists()
    assert len(list(dest.rglob('*.mp3'))) == 2


@pytest.mark.skipif(not shutil.which('ffmpeg'), reason='Optional local FFmpeg decoder unavailable')
def test_decoded_hash_does_not_round_distinct_float_audio_to_32_bit(world):
    db, source, dest = world
    for path, value in [(source / 'a.wav', .25), (dest / 'b.wav', .25 + 2 ** -40)]:
        audio = struct.pack('<d', value) * 1000
        fmt = struct.pack('<HHIIHH', 3, 1, 44100, 44100 * 8, 8, 64)
        path.write_bytes(b'RIFF' + struct.pack('<I', 36 + len(audio)) + b'WAVEfmt ' +
                         struct.pack('<I', 16) + fmt + b'data' + struct.pack('<I', len(audio)) + audio)
    evidence = DuplicateEvidence(db)
    a, b = evidence.inspect(source / 'a.wav'), evidence.inspect(dest / 'b.wav')
    assert a['decodable'] and b['decodable']
    assert a['sample_rate']==44100 and a['channels']==1
    assert a['audio_sha256'] != b['audio_sha256']
