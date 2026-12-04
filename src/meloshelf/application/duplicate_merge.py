"""Conservative pairwise evidence for the existing organizer. No audio writes or provider requests."""
import hashlib
import json
import os
import shutil
import subprocess
import time
import unicodedata
from collections import defaultdict
from pathlib import Path

from meloshelf.application.scanner import LibraryScanner
from meloshelf.infrastructure.organizer import file_sha256
from meloshelf.infrastructure.tags import read_tags


def normalized(value):
    return unicodedata.normalize('NFC', str(value or '')).strip().casefold()


class DuplicateEvidence:
    def __init__(self, database, *, ffmpeg=None):
        self.database = database
        self.ffmpeg = ffmpeg if ffmpeg is not None else shutil.which('ffmpeg')
        self.stats = {'hash_reads': 0, 'audio_reads': 0, 'cache_hits': 0}

    def inspect(self, path):
        path = Path(path)
        before = path.stat()
        identity = [str(path.resolve()), before.st_size, before.st_mtime_ns, before.st_ctime_ns,
                    before.st_dev, before.st_ino, bool(self.ffmpeg)]
        key = 'duplicate-evidence:v2:' + hashlib.sha256(json.dumps(identity).encode()).hexdigest()
        with self.database.read() as db:
            cached = db.execute('SELECT data FROM remote_cache WHERE cache_key=?', (key,)).fetchone()
        if cached:
            self.stats['cache_hits'] += 1
            return json.loads(cached[0])
        data = {'path': str(path), 'size': before.st_size, 'mtime_ns': before.st_mtime_ns,
                'sha256': file_sha256(path), 'tags': read_tags(path), 'audio_sha256': '',
                'decodable': None, 'format': path.suffix.lower().lstrip('.'), 'bitrate': None,
                'sample_rate': None, 'duration': None, 'channels': None, 'bits_per_sample': None}
        self.stats['hash_reads'] += 1
        try:
            from mutagen import File
            audio = File(path)
            if audio and audio.info:
                for field, source in [('bitrate', 'bitrate'), ('sample_rate', 'sample_rate'),
                                      ('duration', 'length'), ('channels', 'channels'),
                                      ('bits_per_sample', 'bits_per_sample')]:
                    data[field] = getattr(audio.info, source, None)
                data['codec'] = type(audio).__name__
        except Exception:
            pass
        if self.ffmpeg:
            # No resampling, channel folding, silence trimming or lossy fingerprint comparison.
            result = subprocess.run([self.ffmpeg, '-nostdin', '-v', 'error', '-xerror', '-i', str(path),
                                     '-map', '0:a:0', '-vn', '-c:a', 'pcm_f64le', '-f', 'hash',
                                     '-hash', 'sha256', '-'], capture_output=True, timeout=180)
            self.stats['audio_reads'] += 1
            data['decodable'] = result.returncode == 0 and result.stdout.startswith(b'SHA256=')
            if data['decodable']:
                data['audio_sha256'] = result.stdout.decode().strip()[7:]
        after = path.stat()
        if (before.st_size, before.st_mtime_ns, before.st_ctime_ns, before.st_ino) != (
                after.st_size, after.st_mtime_ns, after.st_ctime_ns, after.st_ino):
            raise OSError('File changed while duplicate evidence was read')
        # Failed decodes stay retryable; they are not durable positive evidence.
        if data['decodable'] is not False:
            with self.database.write() as db:
                db.execute('INSERT OR REPLACE INTO remote_cache VALUES(?,?,?)',
                           (key, json.dumps(data), int(time.time())))
        return data

    @staticmethod
    def compare(left, right):
        lt, rt = left['tags'], right['tags']
        occurrence = all(normalized(lt.get(k)) == normalized(rt.get(k)) and lt.get(k)
                         for k in ('artist', 'album', 'title'))
        occurrence = bool(occurrence and all(normalized(lt.get(k)) == normalized(rt.get(k))
                                           for k in ('tracknumber', 'discnumber')))
        exact = left['sha256'] == right['sha256']
        pcm = bool(left['audio_sha256'] and left.get('sample_rate') and left.get('channels') and
                   left['audio_sha256'] == right['audio_sha256'] and
                   left['sample_rate'] == right['sample_rate'] and left['channels'] == right['channels'])
        level = 'exact_file' if exact else 'identical_audio' if pcm else 'possible'
        # Different albums/positions are legitimate occurrences, even with identical audio.
        occurrence = occurrence and not left.get('folder_album_conflict') and not right.get('folder_album_conflict')
        safe = (exact or pcm) and occurrence and left.get('decodable') is not False and right.get('decodable') is not False
        return {'incoming': left, 'existing': right, 'evidence': level,
                'same_album_occurrence': occurrence, 'action': 'skip_source' if safe else 'keep_both',
                'recommendation': 'keep_existing' if safe else 'review',
                'reason': ('Identical content in the same album occurrence; source stays in place.' if safe else
                           'Distinct album occurrence is preserved.' if (exact or pcm) else
                           'Audio equivalence is unproven; format and bitrate do not authorize replacement.')}

    def plan(self, source, destination):
        scanner = LibraryScanner()
        failures = []
        def inspect_folder(folder):
            results = []
            for path, _ in scanner.iter_files(Path(folder)):
                try:
                    item = self.inspect(path)
                    relative = path.relative_to(folder)
                    item['folder_album_conflict'] = bool(len(relative.parts) > 1 and item['tags'].get('album') and
                        normalized(path.parent.name) != normalized(item['tags']['album']))
                    results.append(item)
                except (OSError, subprocess.SubprocessError) as exc:
                    failures.append({'path': str(path), 'error': type(exc).__name__})
            return results
        existing = inspect_folder(destination) if Path(destination).exists() else []
        incoming = inspect_folder(source)
        by_file, by_pcm, by_name = defaultdict(list), defaultdict(list), defaultdict(list)
        for item in existing:
            by_file[item['sha256']].append(item)
            if item['audio_sha256']:
                by_pcm[item['audio_sha256']].append(item)
            name_key = (normalized(item['tags'].get('artist')), normalized(item['tags'].get('title')))
            if all(name_key):
                by_name[name_key].append(item)
        comparisons, skips = [], {}
        for item in incoming:
            candidates = {p['path']: p for p in by_file[item['sha256']] + by_pcm[item['audio_sha256']] +
                          by_name[(normalized(item['tags'].get('artist')), normalized(item['tags'].get('title')))]}
            for candidate in candidates.values():
                if candidate['path'] == item['path']:
                    continue
                comparison = self.compare(item, candidate)
                comparisons.append(comparison)
                if comparison['action'] == 'skip_source':
                    skips[item['path']] = {'path': candidate['path'], 'sha256': candidate['sha256'],
                                           'source_sha256': item['sha256']}
            # Incoming duplicates are compared directly to an earlier survivor, never a transitive cluster.
            if item['path'] not in skips:
                by_file[item['sha256']].append(item)
                if item['audio_sha256']:
                    by_pcm[item['audio_sha256']].append(item)
        existing_paths = {i['path'] for i in existing}
        internal = [[i for i in group if i['path'] in existing_paths] for group in by_file.values()]
        internal = [group for group in internal if len(group) > 1]
        digest = hashlib.sha256(json.dumps([(i['path'], i['sha256'], i['mtime_ns']) for i in
                                           sorted(existing + incoming, key=lambda i: i['path'])]).encode()).hexdigest()
        return {'comparisons': comparisons, 'skips': skips, 'destination_internal': internal, 'digest': digest,
                'existing_files': len(existing), 'incoming_files': len(incoming), 'errors': scanner.errors + failures,
                'stats': dict(self.stats), 'source_leftovers': list(skips),
                'proposed_replacements': 0, 'cleanup': 'Review retained source files; no automatic deletion.'}
