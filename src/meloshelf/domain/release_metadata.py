"""Reading a MusicBrainz release lookup into plain data. Pure: no I/O.

parse_release(payload)        the release, its group and every medium's tracklist; None when it is not a release
positions_of(release, rec_id)  where a recording sits on that release (one entry per occurrence, discs kept apart)
version_mismatch(...)          '' when the file and the release describe the same version, else the reason
normalize_isrc(code)           'CCXXXYYNNNNN' or '' (ISO 3901: country, registrant, year, designation)
"""
import re

from meloshelf.domain.artist_credits import parse_artist_credits
from meloshelf.domain.versions import characteristics

_UUID = re.compile(r'^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$', re.I)
_ISRC = re.compile(r'^[A-Z]{2}[A-Z0-9]{3}[0-9]{7}$')
# Version characteristics that make a different recording or edition; 'explicit', 'clean' and 'studio' do not.
DECISIVE = frozenset({'live', 'remix', 'acoustic', 'remaster', 'demo', 'instrumental', 'radio_edit', 'extended',
                      'alternate_take', 'spontaneous'})
_SECONDARY = {'live': 'live', 'remix': 'remix', 'demo': 'demo'}


def normalize_isrc(code) -> str:
    text = re.sub(r'[\s\-]', '', str(code or '')).upper()
    return text if _ISRC.fullmatch(text) else ''


def _int(value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _credit_text(credits) -> str:
    return ''.join(c['name'] + c['joinphrase'] for c in credits).strip()


def parse_release(payload) -> dict | None:
    if not isinstance(payload, dict) or not _UUID.fullmatch(str(payload.get('id') or '')):
        return None
    group = payload.get('release-group') if isinstance(payload.get('release-group'), dict) else {}
    credits = parse_artist_credits(payload)
    media = []
    for medium in payload.get('media') or []:
        if not isinstance(medium, dict) or _int(medium.get('position')) is None:
            continue
        tracks = []
        for track in medium.get('tracks') or []:
            recording = track.get('recording') if isinstance(track, dict) else None
            position = _int(track.get('position')) if isinstance(track, dict) else None
            if not isinstance(recording, dict) or position is None or not _UUID.fullmatch(str(recording.get('id') or '')):
                continue
            length = track.get('length') or recording.get('length')
            isrcs = sorted({i for i in (normalize_isrc(x) for x in recording.get('isrcs') or []) if i})
            tracks.append({'position': position, 'number': str(track.get('number') or position),
                           'title': str(track.get('title') or recording.get('title') or ''),
                           'recording_id': recording['id'].lower(), 'isrcs': isrcs,
                           'length': length / 1000 if isinstance(length, (int, float)) and length > 0 else None,
                           'artist_credits': parse_artist_credits(recording)})
        declared = _int(medium.get('track-count'))
        media.append({'position': _int(medium['position']), 'format': str(medium.get('format') or ''),
                      'track_total': max(declared or 0, len(tracks)), 'tracks': tracks})
    group_id = str(group.get('id') or '')
    date = str(payload.get('date') or '')
    first = str(group.get('first-release-date') or '')
    return {'id': payload['id'].lower(), 'title': str(payload.get('title') or ''), 'date': date,
            'year': date[:4] if date[:4].isdigit() else '', 'original_year': first[:4] if first[:4].isdigit() else '',
            'status': str(payload.get('status') or ''), 'country': str(payload.get('country') or ''),
            'disambiguation': str(payload.get('disambiguation') or ''),
            'artist_credits': credits, 'artist': _credit_text(credits),
            'group_id': group_id.lower() if _UUID.fullmatch(group_id) else '',
            'primary_type': str(group.get('primary-type') or ''),
            'secondary_types': [str(s) for s in group.get('secondary-types') or []],
            'disc_total': len(media), 'media': media}


def positions_of(release: dict, recording_id: str) -> list[dict]:
    out = []
    for medium in release['media']:
        for track in medium['tracks']:
            if track['recording_id'] == (recording_id or '').lower():
                out.append({'disc': medium['position'], 'track': track['position'], 'track_total': medium['track_total'],
                            'number': track['number'], 'title': track['title'], 'isrcs': track['isrcs'],
                            'length': track['length'], 'format': medium['format']})
    return out


def version_mismatch(local_title: str, local_album: str, release: dict, position: dict | None) -> str:
    """'' when the file and the release describe the same version, else a short reason.

    Explicit descriptors are compared: the file's title and album against the release's track title and release title.
    A release-group type (Live, Remix, Demo) supports a descriptor the file names but is not by itself a mismatch: a file
    from a live album rarely says 'live' in its own title. A file that explicitly says 'studio' against a Live release is."""
    local_all = characteristics(local_title) | characteristics(local_album)
    local = local_all & DECISIVE
    typed = {_SECONDARY[s.lower()] for s in release['secondary_types'] if s.lower() in _SECONDARY}
    written = (characteristics((position or {}).get('title', '')) | characteristics(release['title'])) & DECISIVE
    only_file = sorted(local - written - typed)
    only_release = sorted(written - local)
    if 'studio' in local_all and 'live' in typed:
        only_file = sorted(set(only_file) | {'studio'})
        only_release = sorted(set(only_release) | {'live'})
    if not only_file and not only_release:
        return ''
    parts = ([f'the file says {", ".join(only_file)}'] if only_file else []) + \
            ([f'the release says {", ".join(only_release)}'] if only_release else [])
    return '; '.join(parts)
