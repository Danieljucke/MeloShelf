"""Conservative pairwise evidence for the existing organizer. No audio writes or provider requests."""
import hashlib
import json
import os
import shutil
import subprocess
import time
import unicodedata
import re
from collections import defaultdict
from pathlib import Path

from meloshelf.application.scanner import LibraryScanner
from meloshelf.infrastructure.organizer import file_sha256
from meloshelf.infrastructure.tags import read_tags
from meloshelf.infrastructure.fingerprint import no_console_options,locate_fpcalc


def normalized(value):
    return unicodedata.normalize('NFC', str(value or '')).strip().casefold()


def evidence_key(path,stat,ffmpeg,fpcalc):
    identity=[str(Path(path).resolve()),stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns,stat.st_dev,stat.st_ino,bool(ffmpeg),fpcalc]
    return 'duplicate-evidence:v5:'+hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def configured_fpcalc(database):
    from meloshelf.infrastructure.match_store import MatchStore
    from meloshelf.application.config import conventional_fpcalc_dirs
    return locate_fpcalc(configured=MatchStore(database).get_setting('fpcalc_path',''),common_dirs=conventional_fpcalc_dirs()).path


def remember_verified_relocation(database,path,digest,snapshot):
    """Reuse decoded evidence only for a byte-verified move whose filesystem snapshot is still current."""
    path=Path(path);stat=path.stat()
    current=[stat.st_dev,stat.st_ino,stat.st_ctime_ns,stat.st_mtime_ns,stat.st_size]
    if current!=snapshot:
        return False
    with database.read() as db:
        row=db.execute('SELECT data FROM remote_cache WHERE cache_key=?',('duplicate-content:v5:'+digest,)).fetchone()
    if not row:
        return False
    data=json.loads(row[0]);data.update(path=str(path),size=stat.st_size,mtime_ns=stat.st_mtime_ns,file_identity=current)
    key=evidence_key(path,stat,shutil.which('ffmpeg'),configured_fpcalc(database))
    if path.stat()!=stat:
        return False
    with database.write() as db:
        db.execute('INSERT OR REPLACE INTO remote_cache VALUES(?,?,?)',(key,json.dumps(data),int(time.time())))
        db.execute('INSERT OR REPLACE INTO remote_cache VALUES(?,?,?)',('duplicate-content:v5:'+digest,json.dumps(data),int(time.time())))
    return True


class DuplicateEvidence:
    def __init__(self, database, *, ffmpeg=None):
        self.database = database
        self.ffmpeg = ffmpeg if ffmpeg is not None else shutil.which('ffmpeg')
        self.fpcalc = configured_fpcalc(database)
        with database.read() as db:
            row=db.execute('SELECT data FROM remote_cache WHERE cache_key=?',('controlled-encoding-provenance:v1',)).fetchone()
            self.manual={r['path']:dict(r) for r in db.execute("""SELECT m.*,f.os_identity FROM manual_identities m
                JOIN file_instances f ON f.path=m.path AND f.state='present' AND f.instance_id=m.instance_id
                WHERE m.size=f.size AND m.mtime_ns=f.mtime_ns""")}
        self.provenance=json.loads(row[0]) if row else {}
        self.stats = {'hash_reads': 0, 'audio_reads': 0, 'cache_hits': 0}

    def _decorate(self,data):
        data['provenance']=self.provenance.get(data['sha256'])
        manual=self.manual.get(data['path'])
        identity=data.get('file_identity',[])
        if (manual and len(identity)==5 and manual['size']==data['size'] and manual['mtime_ns']==data['mtime_ns']
                and manual['os_identity']==f'{identity[0]}:{identity[1]}'):
            data['file_tags']=dict(data['tags'])
            data['tags']={**data['tags'],**{key:manual[key] for key in ('title','artist','album')}}
            data['human_identity']=True
        return data

    def inspect(self, path):
        path = Path(path)
        before = path.stat()
        key = evidence_key(path,before,self.ffmpeg,self.fpcalc)
        with self.database.read() as db:
            cached = db.execute('SELECT data FROM remote_cache WHERE cache_key=?', (key,)).fetchone()
        if cached:
            self.stats['cache_hits'] += 1
            result=json.loads(cached[0])
            return self._decorate(result)
        data = {'path': str(path), 'size': before.st_size, 'mtime_ns': before.st_mtime_ns,
                'file_identity': [before.st_dev,before.st_ino,before.st_ctime_ns,before.st_mtime_ns,before.st_size],
                'sha256': file_sha256(path), 'tags': read_tags(path), 'audio_sha256': '',
                'decodable': None, 'format': path.suffix.lower().lstrip('.'), 'bitrate': None,
                'sample_rate': None, 'duration': None, 'channels': None, 'bits_per_sample': None}
        self.stats['hash_reads'] += 1
        try:
            from mutagen import File
            audio = File(path)
            if audio is not None and audio.info:
                for field, source in [('bitrate', 'bitrate'), ('sample_rate', 'sample_rate'),
                                      ('duration', 'length'), ('channels', 'channels'),
                                      ('bits_per_sample', 'bits_per_sample')]:
                    data[field] = getattr(audio.info, source, None)
                data['codec'] = type(audio).__name__
            tagged = File(path, easy=True)
            data['recording_ids'] = sorted(str(v) for v in (tagged.get('musicbrainz_trackid', []) if tagged is not None else []))
        except Exception:
            pass
        if self.ffmpeg:
            # No resampling, channel folding, silence trimming or lossy fingerprint comparison.
            result = subprocess.run([self.ffmpeg, '-nostdin', '-v', 'error', '-xerror', '-i', str(path),
                                     '-map', '0:a:0', '-vn', '-c:a', 'pcm_f64le', '-f', 'hash',
                                     '-hash', 'sha256', '-'], capture_output=True, timeout=180,**no_console_options())
            self.stats['audio_reads'] += 1
            data['decodable'] = result.returncode == 0 and result.stdout.startswith(b'SHA256=')
            if data['decodable']:
                data['audio_sha256'] = result.stdout.decode().strip()[7:]
        if self.fpcalc and data['decodable']:
            try:
                result = subprocess.run([self.fpcalc, '-raw', '-json', '-length', '0', str(path)],
                                        capture_output=True, timeout=180,**no_console_options())
                if result.returncode == 0:
                    fingerprint = json.loads(result.stdout)
                    raw = fingerprint.get('fingerprint')
                    if isinstance(raw, list) and all(isinstance(n, int) for n in raw):
                        data['fingerprint'] = raw
                        data['fingerprint_duration'] = fingerprint.get('duration')
            except (ValueError, subprocess.SubprocessError, OSError):
                pass
        after = path.stat()
        if (before.st_size, before.st_mtime_ns, before.st_ctime_ns, before.st_ino) != (
                after.st_size, after.st_mtime_ns, after.st_ctime_ns, after.st_ino):
            raise OSError('File changed while duplicate evidence was read')
        # Failed decodes stay retryable; they are not durable positive evidence.
        if data['decodable'] is not False:
            with self.database.write() as db:
                db.execute('INSERT OR REPLACE INTO remote_cache VALUES(?,?,?)',
                           (key, json.dumps(data), int(time.time())))
                db.execute('INSERT OR REPLACE INTO remote_cache VALUES(?,?,?)',
                           ('duplicate-content:v5:'+data['sha256'],json.dumps(data),int(time.time())))
        return self._decorate(data)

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
        acoustic = acoustic_similarity(left.get('fingerprint', []), right.get('fingerprint', []))
        duration_a, duration_b = left.get('duration'), right.get('duration')
        duration_agrees = bool(duration_a and duration_b and abs(duration_a - duration_b) <= .25)
        identity_agrees = bool(set(left.get('recording_ids', [])) & set(right.get('recording_ids', [])))
        identity_conflict=bool(left.get('recording_ids') and right.get('recording_ids') and not identity_agrees)
        versions_agree = version_terms(lt.get('title', '') + ' ' + lt.get('album', '')) == version_terms(rt.get('title', '') + ' ' + rt.get('album', ''))
        strong = bool(acoustic is not None and acoustic >= .99 and duration_agrees and identity_agrees and versions_agree
                      and all(normalized(lt.get(k)) == normalized(rt.get(k)) and lt.get(k) for k in ('title','artist')))
        provenance_a,provenance_b=left.get('provenance') or {},right.get('provenance') or {}
        same_reference=bool(provenance_a.get('master_sha256') and provenance_a.get('master_sha256')==provenance_b.get('master_sha256'))
        strong = strong or bool(same_reference and duration_agrees and versions_agree)
        different = bool(not exact and not pcm and ((duration_a and duration_b and abs(duration_a-duration_b)>3)
                         or not versions_agree or acoustic is not None and acoustic < .7))
        level = 'exact_file' if exact else 'identical_audio' if pcm else 'confirmed_recording' if strong else 'different_recording' if different else 'possible'
        # Different albums/positions are legitimate occurrences, even with identical audio.
        occurrence = occurrence and not identity_conflict and not left.get('folder_album_conflict') and not right.get('folder_album_conflict')
        safe = (exact or pcm) and occurrence and left.get('decodable') is not False and right.get('decodable') is not False
        quality, quality_reason = quality_recommendation(left, right, level)
        pair_id = hashlib.sha256(json.dumps([left['path'],right['path'],left['sha256'],right['sha256']]).encode()).hexdigest() if 'path' in left and 'path' in right else ''
        return {'incoming': {k:v for k,v in left.items() if k!='fingerprint'},
                'existing': {k:v for k,v in right.items() if k!='fingerprint'}, 'evidence': level, 'id': pair_id,
                'acoustic_similarity': acoustic, 'recording_ids_agree': identity_agrees, 'duration_agrees': duration_agrees,
                'same_album_occurrence': occurrence, 'action': 'skip_source' if safe else 'keep_both',
                'recommendation': 'keep_existing' if safe else 'review',
                'quality': quality, 'quality_reason': quality_reason,
                'reason': ('Identical content in the same album occurrence; source stays in place.' if safe else
                           'Album, version or identity context differs; both occurrences are preserved.' if (exact or pcm) else
                           'Controlled derivation and duration agree; replacement requires your explicit choice.' if strong and same_reference else
                           'Full fingerprint, duration, recording identity and variant evidence agree; replacement requires your explicit choice.' if strong else
                           'Recording variant, duration or acoustic evidence differs; both versions are preserved.' if different else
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
        for item in existing:
            item['location']='destination'
        for item in incoming:
            item['location']='incoming'
        by_file, by_pcm, by_name, by_id = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list)
        for item in existing:
            by_file[item['sha256']].append(item)
            if item['audio_sha256']:
                by_pcm[item['audio_sha256']].append(item)
            name_key = (normalized(item['tags'].get('artist')), normalized(item['tags'].get('title')))
            if all(name_key):
                by_name[name_key].append(item)
            for identity in item.get('recording_ids', []):
                by_id[identity].append(item)
        comparisons, skips = [], {}
        for item in incoming:
            candidates = {p['path']: p for p in by_file[item['sha256']] + by_pcm[item['audio_sha256']] +
                          by_name[(normalized(item['tags'].get('artist')), normalized(item['tags'].get('title')))] +
                          [p for identity in item.get('recording_ids', []) for p in by_id[identity]]}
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
                name_key=(normalized(item['tags'].get('artist')),normalized(item['tags'].get('title')))
                if all(name_key):
                    by_name[name_key].append(item)
                for identity in item.get('recording_ids',[]):
                    by_id[identity].append(item)
        existing_paths = {i['path'] for i in existing}
        internal = [[i for i in group if i['path'] in existing_paths] for group in by_file.values()]
        internal = [[{k:v for k,v in item.items() if k!='fingerprint'} for item in group] for group in internal if len(group) > 1]
        digest = hashlib.sha256(json.dumps([(i['path'], i['sha256'], i['mtime_ns']) for i in
                                           sorted(existing + incoming, key=lambda i: i['path'])]).encode()).hexdigest()
        return {'comparisons': comparisons, 'skips': skips, 'destination_internal': internal, 'digest': digest,
                'existing_files': len(existing), 'incoming_files': len(incoming), 'errors': scanner.errors + failures,
                'stats': dict(self.stats), 'source_leftovers': list(skips),
                'proposed_replacements': 0, 'cleanup': 'Review retained source files; no automatic deletion.'}


def version_terms(text):
    return set(re.findall(r'\b(?:live|acoustic|remix|instrumental|clean|explicit|radio|edit|remaster\w*|sped|extended)\b', normalized(text)))


def acoustic_similarity(left, right):
    if min(len(left), len(right)) < 100 or min(len(set(left)),len(set(right))) < 20:
        return None  # Short or low-entropy audio is not discriminating evidence.
    best = 0.0
    for offset in range(-3, 4):
        a, b = left[max(offset,0):], right[max(-offset,0):]
        length = min(len(a),len(b))
        if length / max(len(left),len(right)) < .98:
            continue
        quarter = max(1,length//4)
        scores = [1-sum(((x ^ y) & 0xffffffff).bit_count() for x,y in zip(a[start:start+quarter],b[start:start+quarter]))/(32*len(a[start:start+quarter]))
                  for start in range(0,length,quarter) if min(len(a[start:start+quarter]),len(b[start:start+quarter])) == len(a[start:start+quarter])]
        score = 1-sum(((x ^ y) & 0xffffffff).bit_count() for x,y in zip(a[:length],b[:length]))/(32*length)
        if scores and min(scores) >= .97:
            best=max(best,score)
    return best


def quality_recommendation(left, right, level):
    if level not in ('exact_file','identical_audio','confirmed_recording'):
        return 'insufficient_evidence', 'Recording equivalence is not established.'
    if left.get('decodable') is False and right.get('decodable') is True:
        return 'keep_existing', 'Only the existing file passed the complete decode integrity check.'
    if right.get('decodable') is False and left.get('decodable') is True:
        return 'prefer_incoming', 'Only the incoming file passed the complete decode integrity check.'
    a,b=left.get('provenance') or {},right.get('provenance') or {}
    known_lineage=bool(a.get('master_sha256') and a.get('master_sha256')==b.get('master_sha256'))
    if any(str(item.get('codec',item.get('format',''))).lower()=='flac' for item in (left,right)) and not known_lineage:
        return 'insufficient_evidence','FLAC source provenance is unverified. Identical bytes or samples can establish content equality, not lossless ancestry.'
    if level in ('exact_file','identical_audio'):
        return 'equivalent_quality', 'The file bytes or complete decoded samples are identical.'
    if a.get('master_sha256') and a.get('master_sha256')==b.get('master_sha256'):
        if a.get('lossless_chain') != b.get('lossless_chain'):
            return ('prefer_incoming' if a.get('lossless_chain') else 'keep_existing'), 'Verified controlled lineage preserves the original PCM in the lossless chain; the other chain includes lossy encoding.'
        if a.get('lossy_steps') is not None and b.get('lossy_steps') is not None and a['lossy_steps']!=b['lossy_steps']:
            return ('prefer_incoming' if a['lossy_steps']<b['lossy_steps'] else 'keep_existing'), 'Verified derivation includes fewer lossy processing stages. This does not establish a general perceptual-quality ranking.'
        if a.get('direct_master_encode') and b.get('direct_master_encode') and left.get('codec')==right.get('codec') and left.get('bitrate') and right.get('bitrate') and left['bitrate']!=right['bitrate']:
            return ('prefer_incoming' if left['bitrate']>right['bitrate'] else 'keep_existing'), 'Controlled direct encodes of one verified PCM reference use the same codec; prefer the larger encoding budget. This is not a perceptual quality guarantee.'
    return 'insufficient_evidence', 'Encoding metrics cannot establish source ancestry or audible superiority; lossless origin is unverified.'


def register_controlled_provenance(database, manifest, *, ffmpeg=None):
    """Explicit owner-authorized qualification input, never inferred from library tags or containers.

    The caller supplies a private generation manifest. Hashes and lossless PCM edges are independently verified.
    Lossy derivation edges are trusted only as the owner's recorded generation procedure, not inferred acoustically.
    """
    executable=ffmpeg or shutil.which('ffmpeg')
    if not executable or manifest.get('origin') not in ('owner-authorized-controlled-pcm','owner-authorized-derived-audio'):
        raise ValueError('A controlled generation manifest and decoder are required')
    records={}
    pcm={}
    for item in manifest['files']:
        path=Path(item['path'])
        digest=file_sha256(path)
        if digest!=item['sha256']:
            raise ValueError('Controlled reference checksum mismatch')
        result=subprocess.run([executable,'-nostdin','-v','error','-xerror','-i',str(path),'-map','0:a:0','-c:a','pcm_f64le','-f','hash','-hash','sha256','-'],capture_output=True,check=True,timeout=180,**no_console_options())
        pcm[item['name']]=result.stdout.decode().strip()
        if item['name']==manifest['master']:
            if item.get('parent') or (manifest['origin']=='owner-authorized-controlled-pcm' and item['encoding']!='pcm'):
                raise ValueError('Controlled root must have the documented original encoding')
            lossless=manifest['origin']=='owner-authorized-controlled-pcm'
            records[item['name']]={'sha256':digest,'master_sha256':digest,'lossless_chain':lossless,'direct_master_encode':False,'lossy_steps':0 if lossless else 1}
        else:
            parent=records[item['parent']]
            lossless=item['encoding'] in ('pcm','lossless')
            if lossless and pcm[item['name']]!=pcm[item['parent']]:
                raise ValueError('A claimed lossless encoding changed PCM')
            records[item['name']]={'sha256':digest,'master_sha256':parent['master_sha256'],
                'lossless_chain':bool(lossless and parent['lossless_chain']),
                'direct_master_encode':item['parent']==manifest['master'],
                'lossy_steps':parent['lossy_steps']+(0 if lossless else 1)}
    registry={r['sha256']:r for r in records.values()}
    with database.write() as db:
        previous=db.execute('SELECT data FROM remote_cache WHERE cache_key=?',('controlled-encoding-provenance:v1',)).fetchone()
        if previous:
            registry={**json.loads(previous[0]),**registry}
        db.execute('INSERT OR REPLACE INTO remote_cache VALUES(?,?,?)',('controlled-encoding-provenance:v1',json.dumps(registry),int(time.time())))
    return registry
