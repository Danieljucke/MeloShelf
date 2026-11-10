"""Reproducible scale benchmark on SYNTHETIC entries.

Creates N tiny placeholder files in a work folder, scans them with generated
tags, and measures scanning, incremental rescans, crash recovery and the queries
the interface runs. Tag parsing and audio decoding are NOT measured here: the
files are not real audio. Use it to track regressions, not to predict the speed
of a real collection.

    python scripts/benchmark_scan.py --files 10000 --work <empty folder>
"""
import argparse
import statistics
import sys
import threading
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from meloshelf.application.jobs import JobService
from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.match_store import MatchStore
from meloshelf.infrastructure.repository import LibraryRepository


class Crash(BaseException):
    """Ends the worker thread without cleanup, like a killed process."""


def make_files(root: Path, count: int) -> None:
    for n in range(count):
        folder = root / f'artist{n % 800:03}' / f'album{n % 4}'
        if n < 3200:
            folder.mkdir(parents=True, exist_ok=True)
        (folder / f'{n:06}.mp3').write_bytes(b'\0' * 64)


def synthetic_tags(path: Path) -> dict:
    n = int(path.stem)
    if n % 10 == 9:
        return {}
    return {'title': f'Song {n}', 'artist': f'Artist {n % 800}', 'album': f'Album {n % 3200}', 'date': str(1970 + n % 55)}


def timed(label: str, call, repeat: int = 15) -> None:
    samples = []
    for _ in range(repeat):
        started = time.perf_counter()
        call()
        samples.append((time.perf_counter() - started) * 1000)
    print(f'  {label:<46} median {statistics.median(samples):7.1f} ms   max {max(samples):7.1f} ms')


def run_scan(service: JobService, root: Path) -> tuple[dict, float]:
    started = time.perf_counter()
    job_id = service.start_scan(str(root))['job_id']
    assert service.wait(job_id, 3600)
    return next(j for j in service.activity()['jobs'] if j['id'] == job_id), time.perf_counter() - started


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--files', type=int, required=True)
    parser.add_argument('--work', type=Path, required=True, help='empty folder for the placeholder files and database')
    args = parser.parse_args()
    root = args.work / 'library'
    if root.exists() or (args.work / 'bench.sqlite3').exists():
        parser.error('the work folder must not contain an earlier run')
    threading.excepthook = lambda hook_args: None

    started = time.perf_counter()
    make_files(root, args.files)
    print(f'{args.files:,} synthetic entries created in {time.perf_counter() - started:.1f} s (not part of the measurements)')
    database = Database(args.work / 'bench.sqlite3')
    database.initialize()

    # 1. first scan, interrupted two thirds of the way through, then recovered
    seen = [0]

    def crashing(path):
        seen[0] += 1
        if seen[0] == args.files * 2 // 3:
            raise Crash()
        return synthetic_tags(path)

    tracemalloc.start()
    started = time.perf_counter()
    crashed = JobService(database, tag_reader=crashing)
    job_id = crashed.start_scan(str(root))['job_id']
    crashed.wait(job_id, 3600)
    first_part = time.perf_counter() - started
    restart = time.perf_counter()
    service = JobService(database, tag_reader=synthetic_tags)
    interrupted = service.activity()['jobs'][0]
    recovery = time.perf_counter() - restart
    resumed = time.perf_counter()
    assert service.resume(job_id)['started'] and service.wait(job_id, 3600)
    second_part = time.perf_counter() - resumed
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    job = service.activity()['jobs'][0]
    total = first_part + second_part
    print(f'first scan       {total:6.1f} s  ({args.files / total:,.0f} files/s)  peak traced memory {peak / 1e6:.1f} MB  state {job["state"]}')
    print(f'crash recovery   detected {interrupted["state"]} with {interrupted["counters"]["done"]:,} committed in {recovery * 1000:.0f} ms; '
          f'resume finished the other {interrupted["counters"]["pending"]:,} without re-reading')
    assert job['counters']['done'] == args.files, job['counters']

    # 2. incremental rescan: nothing changed
    job, elapsed = run_scan(service, root)
    print(f'incremental scan {elapsed:6.1f} s  skipped {job["counters"]["skipped"]:,}  re-read {job["counters"]["done"]:,}')

    # 3. the queries behind the interface
    repo, store = LibraryRepository(database), MatchStore(database)
    print('interface queries:')
    timed('activity (dashboard poll)', service.activity)
    timed('songs page 1', lambda: repo.list_tracks(limit=50))
    timed('songs last page', lambda: repo.list_tracks(limit=50, offset=args.files - 50))
    timed('songs count', repo.count_tracks)
    timed('songs search "Song 4999"', lambda: (repo.list_tracks(limit=50, query='Song 4999'), repo.count_tracks(query='Song 4999')))
    timed('artists page 1 (whole-library aggregate)', lambda: repo.artists(limit=60))
    timed('albums page 1 (whole-library aggregate)', lambda: repo.albums(limit=60))
    timed('identification summary', repo.identification_summary)
    timed('identify queue (next 100)', lambda: repo.awaiting_identification(100))
    timed('matches page', lambda: store.list_results(50))
    print('integrity:', database.integrity_check() or 'ok', f'| database size {(args.work / "bench.sqlite3").stat().st_size / 1e6:.1f} MB')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
