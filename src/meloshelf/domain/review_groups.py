"""Needs Review: which file names say nothing useful, which waiting songs belong together, and which known artist a
suggested name refers to. Pure functions over the review items the API builds; nothing here touches the disk.

A group never shares a path with another group. Precedence: a song the catalogue found by its name with a strong match
comes first, then a song with an "Artist - Title" reading, then the songs of a folder, then songs whose file name is
generic.
"""
import os
import re
from typing import Iterable

GENERIC_WORDS = frozenset('track piste audio aud wa rec recording new untitled unknown'.split())
_NAME_PARTS = re.compile(r'[\s\-_.()\d]+')
_PUNCTUATION = re.compile(r'[\W_]+')
EXAMPLES = 2
FOLDER_MIN = 3


def is_generic_name(stem: str) -> bool:
    """True when nothing is left of the name once digits, separators and generic words are removed."""
    return all(part in GENERIC_WORDS for part in _NAME_PARTS.split(stem.casefold()) if part)


def _artist_key(name: str) -> str:
    key = _PUNCTUATION.sub(' ', name.casefold()).strip()
    return key[4:] if key.startswith('the ') else key


def _known_index(known: Iterable[str]) -> dict:
    index: dict = {}
    for artist in known:
        key = _artist_key(artist)
        if key:
            index.setdefault(key, artist)
    return index


def match_known_artist(name: str, known: Iterable[str]) -> str | None:
    """The library's own spelling of this artist, or None. Case, punctuation and a leading "The" do not count."""
    key = _artist_key(name)
    return _known_index(known).get(key) if key else None


def _artist_title_reading(item: dict) -> dict | None:
    """The one-click "Artist - Title" reading: the order the person's fixes taught for this folder, else Artist - Title."""
    for candidate in item.get('candidates', []):
        if candidate.get('source') == 'filename' and candidate.get('evidence') == 'learned' \
                and candidate.get('title') and candidate.get('artist'):
            return candidate
    for candidate in item.get('candidates', []):
        if candidate.get('source') == 'filename' and candidate.get('order') == 'artist_title' \
                and candidate.get('title') and candidate.get('artist'):
            return candidate
    return None


def _catalog_reading(item: dict) -> dict | None:
    """A strong match found by the song's name: title, artist and length agree with one catalogue recording."""
    return next((c for c in item.get('candidates', []) if c.get('source') == 'catalog' and c.get('strong')
                 and c.get('title') and c.get('artist')), None)


def _first_filename_reading(item: dict) -> dict:
    return next((c for c in item.get('candidates', []) if c.get('source') == 'filename'), {})


def _group(kind: str, key: str, members: list[dict], reading_of, index: dict) -> dict:
    examples = []
    for item in members[:EXAMPLES]:
        reading = reading_of(item)
        artist = reading.get('artist') or ''
        spelled = index.get(_artist_key(artist)) if artist else None
        examples.append({'name': item['name'], 'title': reading.get('title') or '',
                         'artist': spelled or artist, 'matched': spelled is not None})
    return {'kind': kind, 'key': key, 'size': len(members), 'paths': [m['path'] for m in members], 'examples': examples}


def group_review_items(items: list[dict], known_artists: Iterable[str]) -> list[dict]:
    """Groups for the waiting songs, in display order: songs found by name, artist readings, then folders (largest
    first), then generic names."""
    index = _known_index(known_artists)
    catalog = [item for item in items if _catalog_reading(item) is not None]
    taken = {item['path'] for item in catalog}
    artist_title = [item for item in items if item['path'] not in taken and _artist_title_reading(item) is not None]
    taken.update(item['path'] for item in artist_title)
    remaining = [item for item in items if item['path'] not in taken]

    by_folder: dict[str, list[dict]] = {}
    for item in remaining:
        folder = item.get('origin_folder') or ''
        if folder:
            by_folder.setdefault(folder, []).append(item)
    folders = sorted(((folder, members) for folder, members in by_folder.items() if len(members) >= FOLDER_MIN),
                     key=lambda pair: (-len(pair[1]), pair[0]))
    for _, members in folders:
        taken.update(item['path'] for item in members)

    generic = [item for item in remaining if item['path'] not in taken
               and is_generic_name(os.path.splitext(item['name'])[0])]

    groups = []
    if catalog:
        groups.append(_group('catalog', 'catalog', catalog, _catalog_reading, index))
    if artist_title:
        groups.append(_group('artist_title', 'artist_title', artist_title, _artist_title_reading, index))
    for folder, members in folders:
        groups.append(_group('folder', folder, members, _first_filename_reading, index))
    if generic:
        groups.append(_group('no_name', 'no_name', generic, _first_filename_reading, index))
    return groups
