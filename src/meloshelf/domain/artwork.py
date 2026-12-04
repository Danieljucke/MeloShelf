"""Artwork rules. Pure.

Licences: only openly reusable licences are accepted for downloaded photographs: CC0, public domain, CC BY and CC BY-SA.
Anything with a non-commercial or no-derivatives term, fair-use claims, 'all rights reserved' and unknown licences are
refused. Images are accepted only when the bytes really are the declared type (JPEG or PNG).
"""
import re

IMAGE_TYPES = {'image/jpeg': (b'\xff\xd8\xff',), 'image/png': (b'\x89PNG\r\n\x1a\n',)}
EXTENSION = {'image/jpeg': 'jpg', 'image/png': 'png'}
UUID = re.compile(r'^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$', re.IGNORECASE)


def license_acceptable(name: str) -> bool:
    text = ' '.join((name or '').lower().replace('_', ' ').split())
    if not text:
        return False
    if text.startswith('cc0') or text.startswith('public domain') or text == 'pd' or text.startswith('pd-') \
            or text.startswith('pd '):
        return True
    if text.startswith('cc by'):
        parts = re.split(r'[\s\-]+', text)
        return 'nc' not in parts and 'nd' not in parts
    return False


MAX_EDGE = 16_384                 # pixels; no photograph or cover needs more
MAX_PIXELS = 100_000_000          # a decoded image of this size is already about 400 MB in a browser


def image_dimensions(data: bytes) -> tuple[int, int] | None:
    """(width, height) read from the header of a PNG or JPEG without decoding it, or None when the header cannot be read."""
    if data.startswith(IMAGE_TYPES['image/png'][0]):
        if len(data) >= 24 and data[12:16] == b'IHDR':
            return int.from_bytes(data[16:20], 'big'), int.from_bytes(data[20:24], 'big')
        return None
    if data.startswith(IMAGE_TYPES['image/jpeg'][0][:2]):
        i, n = 2, len(data)
        while i + 9 < n:
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker == 0xFF:
                i += 1
                continue
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:       # markers without a length
                i += 2
                continue
            length = int.from_bytes(data[i + 2:i + 4], 'big')
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):       # a frame header
                return int.from_bytes(data[i + 7:i + 9], 'big'), int.from_bytes(data[i + 5:i + 7], 'big')
            i += 2 + max(length, 2)
        return None
    return None


def sniff_image(data: bytes) -> str | None:
    """The content type the bytes really are, or None. An image whose own header declares absurd dimensions (a decompression
    bomb: a few kilobytes that decode to gigabytes) is not accepted either; an unreadable header is left to the viewer."""
    for content_type, signatures in IMAGE_TYPES.items():
        if any(data.startswith(sig) for sig in signatures):
            size = image_dimensions(data)
            if size and (size[0] > MAX_EDGE or size[1] > MAX_EDGE or size[0] * size[1] > MAX_PIXELS):
                return None
            return content_type
    return None


def verified_release(album_title: str, release_lists) -> dict:
    """Which release, if any, do the approved recordings of an album agree on?

    `release_lists` has one list of release details ({'id', 'title', ...}) per approved recording, taken from the
    candidate that recording was approved as. A release counts for a recording when its title matches the album title
    (ignoring case, accents and punctuation) and its id is a real UUID. The releases common to EVERY approved recording
    are the candidates: exactly one is 'verified'; several equally good editions are 'ambiguous'; none is 'unverified'.
    Editions with their own titles (a deluxe edition) are told apart by title and id.
    """
    from meloshelf.domain.artists import canonical_key
    wanted = canonical_key(album_title)
    if not wanted or not release_lists:
        return {'state': 'unverified', 'release_id': None, 'release_ids': [],
                'reason': 'no approved recording of this album carries release information'}
    common = None
    group_of = {}
    for details in release_lists:
        ids = set()
        for d in details:
            if canonical_key(d.get('title', '')) == wanted and UUID.match(d.get('id', '')):
                ids.add(d['id'].lower())
                if UUID.match(d.get('group_id', '') or ''):
                    group_of.setdefault(d['id'].lower(), d['group_id'].lower())
        common = ids if common is None else common & ids
    common = sorted(common or [])
    if len(common) == 1:
        return {'state': 'verified', 'release_id': common[0], 'release_ids': common,
                'reason': f'{len(release_lists)} approved recording(s) agree on one release with this title'}
    if len(common) > 1:
        groups = {group_of.get(r) for r in common}
        if len(groups) == 1 and None not in groups:
            # Several editions, all in one release group: the album is verified, the edition is not.
            return {'state': 'verified_group', 'release_id': None, 'release_ids': common, 'group_id': groups.pop(),
                    'reason': f'{len(common)} editions share one release group; the album is verified, the edition is not'}
        return {'state': 'ambiguous', 'release_id': None, 'release_ids': common,
                'reason': f'{len(common)} editions share this title; the recordings cannot tell them apart'}
    return {'state': 'unverified', 'release_id': None, 'release_ids': [],
            'reason': 'the approved recordings do not agree on a release with this title'}
