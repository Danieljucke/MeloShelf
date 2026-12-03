"""Disposable synthetic benchmark for Library Health's quick indexed-file check."""
import json
import tempfile
import time
from pathlib import Path

from meloshelf.application.library_health import LibraryHealth
from meloshelf.infrastructure.database import Database


with tempfile.TemporaryDirectory(prefix='meloshelf-health-') as folder:
    root = Path(folder)
    music = root / 'music'
    music.mkdir()
    database = Database(root / 'library.sqlite3')
    database.initialize()
    results = []
    previous = 0
    for count in (5000, 10000, 50000):
        started = time.perf_counter()
        rows = []
        for number in range(previous, count):
            path = music / f'{number:05d}.mp3'
            path.write_bytes(b'a')
            stat = path.stat()
            rows.append((str(path), stat.st_size, '.mp3', stat.st_mtime_ns,
                         f'Song {number}', 'Artist', 'Album', '', 'tagged'))
        with database.write() as connection:
            connection.executemany("""INSERT INTO tracks(path,size,extension,mtime_ns,title,artist,album,year,status)
                                  VALUES(?,?,?,?,?,?,?,?,?)""", rows)
        setup = time.perf_counter() - started
        health = LibraryHealth(database)
        started = time.perf_counter()
        health.start()
        while health.status()['state'] in ('running', 'paused'):
            time.sleep(.01)
        duration = time.perf_counter() - started
        status = health.status()
        assert status['state'] == 'completed' and status['checked'] == count and not status['counts']
        results.append({'tracks': count, 'setup_seconds': round(setup, 3),
                        'quick_check_seconds': round(duration, 3)})
        previous = count
    print(json.dumps(results, indent=2))
