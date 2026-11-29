"""Lessons from the person's own fixes in Needs Review. Pure: no I/O.

Each lesson comes only from a fix a person saved, by comparing the file name with what they typed:

- order     in this folder, names put the artist first ("artist_title") or last ("title_artist").
- noise     a short piece of text the person removed from the suggested title. Used once two different files agree.
- spelling  the person's spelling of the artist the name spelled another way (accents, case, a small typo).

A lesson only improves the suggestions shown for review. It never moves a file, never confirms a song on its own and
never outweighs a file's own tags or a match from the sound.
"""
import re
from collections import Counter
from difflib import SequenceMatcher

from meloshelf.domain.artists import canonical_key
from meloshelf.domain.fallback import parse_filename
from meloshelf.domain.filename_order import sides

KINDS = ('order', 'noise', 'spelling')
NOISE_MIN_FILES = 2
NOISE_MAX_WORDS = 4
NOISE_MAX_CHARS = 40
SPELLING_SIMILARITY = 0.85
_EDGES = ' -_.,;:|~()[]{}'


def _similar(a: str, b: str) -> bool:
    a, b = canonical_key(a), canonical_key(b)
    return bool(a and b) and (a == b or SequenceMatcher(None, a, b).ratio() >= SPELLING_SIMILARITY)


def _contains(side: str, title: str) -> bool:
    key = canonical_key(title)
    return bool(key) and key in canonical_key(side)


def _leftover(suggested: str, title: str) -> str:
    """What the person removed from the suggested title, when their title is a piece of it. '' otherwise."""
    at = suggested.casefold().find(title.strip().casefold())
    if at < 0 or canonical_key(suggested) == canonical_key(title):
        return ''
    rest = (suggested[:at] + ' ' + suggested[at + len(title.strip()):]).strip(_EDGES)
    rest = re.sub(r'\s+', ' ', rest)
    if not re.search(r'\w', rest) or len(rest) > NOISE_MAX_CHARS or len(rest.split()) > NOISE_MAX_WORDS:
        return ''
    return rest


def lessons_from(filename: str, title: str, artist: str) -> list[dict]:
    """[{'kind', 'key', 'value'}] learned from one saved fix of one file."""
    title, artist = title.strip(), artist.strip()
    if not title or not artist:
        return []
    lessons = []
    suggested_title, suggested_artist = parse_filename(filename).title, ''
    split = sides(filename)
    if split:
        left, right = split
        is_artist = lambda side: _similar(artist, side) or _contains(side, artist)    # noqa: E731
        if is_artist(left) and _contains(right, title):
            lessons.append({'kind': 'order', 'key': '', 'value': 'artist_title'})
            suggested_artist, suggested_title = left, right
        elif is_artist(right) and _contains(left, title):
            lessons.append({'kind': 'order', 'key': '', 'value': 'title_artist'})
            suggested_artist, suggested_title = right, left
    for suggested, typed in ((suggested_title, title), (suggested_artist, artist)):
        noise = _leftover(suggested, typed) if suggested else ''
        if noise:
            lessons.append({'kind': 'noise', 'key': canonical_key(noise), 'value': noise})
    if suggested_artist and suggested_artist != artist and _similar(suggested_artist, artist):
        lessons.append({'kind': 'spelling', 'key': canonical_key(suggested_artist), 'value': artist})
    return lessons


def preferred_order(orders: list[str]) -> str:
    """The order most fixes in a folder followed; '' when there are none or they are tied."""
    counts = Counter(o for o in orders if o in ('artist_title', 'title_artist')).most_common()
    if not counts or (len(counts) > 1 and counts[0][1] == counts[1][1]):
        return ''
    return counts[0][0]


def learned_noise(rows: list[dict]) -> dict:
    """{key: text} for noise removed from at least NOISE_MIN_FILES different files."""
    files: dict = {}
    text: dict = {}
    for row in rows:
        files.setdefault(row['key'], set()).add(row['path'])
        text.setdefault(row['key'], row['value'])
    return {key: text[key] for key, paths in files.items() if key and len(paths) >= NOISE_MIN_FILES}


def clean_title(title: str, noise: dict) -> str:
    """The title without learned noise, in any bracket or case. Never returns an empty title."""
    cleaned = title
    for value in noise.values():
        pattern = r'[\(\[]?\s*(?<!\w)' + re.escape(value) + r'(?!\w)\s*[\)\]]?'
        cleaned = re.sub(pattern, ' ', cleaned, flags=re.I)
    cleaned = re.sub(r'\(\s*\)|\[\s*\]', ' ', cleaned)
    cleaned = re.sub(r'\s+', ' ', cleaned).strip(' -,')
    return cleaned or title


def apply_spelling(artist: str, spelling: dict) -> str:
    return spelling.get(canonical_key(artist), artist) if artist else artist
