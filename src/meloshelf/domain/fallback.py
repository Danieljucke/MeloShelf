"""Filename parsing for metadata-only fallback recognition.

Pure rules, no I/O. A parse proposes text that may be searched; it never proves a recording's identity, and
its output is never treated as an acoustic match. Presentation noise (official audio, lyric videos, bitrate
tags, download identifiers) is removed and recorded, so the removal can be inspected. Version descriptors
(live, acoustic, remix, ...) are kept and also reported as structured terms.
"""
import re
import unicodedata
from dataclasses import dataclass, field

from meloshelf.domain.versions import characteristics

AUDIO_EXTENSIONS = ('.mp3', '.flac', '.m4a', '.aac', '.ogg', '.opus', '.wav', '.aiff', '.aif')
_LEADING_TRACK = re.compile(r'^\s*(\d{1,3})(?:\s+|\.\s+)(?=[^\W\d_])')  # a track number precedes a word, not a dash
_LEADING_DISC_TRACK = re.compile(r'^\s*(\d)-(\d{2})\s+(?=[^\W\d_])')       # "1-03 Song": disc 1, track 3
_LEADING_DASHED_TRACK = re.compile(r'^\s*(\d{1,2})-(?=[^\W\d_])')          # "01-Song"
_LEADING_BRACKETED_TRACK = re.compile(r'^\s*[\(\[](\d{1,3})[\)\]]\s*(?=[^\W\d_])')  # "(07) Song", "[12] Song"
_FEATURE = re.compile(r'[\(\[]?\s*\b(?:featuring|feat|ft)\.?\s+([^()\[\]]+?)\s*[\)\]]?(?=\s*(?:-\s|$|\())', re.I)
_WEBSITE = re.compile(r'[\(\[]?\s*(?:https?://)?(?:www\.)[\w-]+(?:\.[\w-]+)+(?:/\S*)?\s*[\)\]]?'
                      r'|[\(\[]\s*[\w-]+\.(?:com|net|org|ng|co|io|me|info|biz|fm|tv)\s*[\)\]]', re.I)
_HANDLE = re.compile(r'(?<!\S)@\w+')
_NOISE_PATTERNS = [
    r'[\(\[]\s*(?:official\s+(?:music\s+)?(?:audio|video)|lyric\s+video|lyrics?(?:\s+video)?|ep\s+visual|viral\s+video)\s*[\)\]]',
    r'[\(\[]\s*official\s+(?:hd\s+|4k\s+)?(?:lyric\s+|music\s+)?(?:audio|video|visuali[sz]er)\s*[\)\]]',
    r'[\(\[]\s*(?:visuali[sz]er|hq|hd|4k)\s*[\)\]]',
    r'[\(\[]\s*(?:clip|audio|vid[ée]o|videoclip)\s+(?:officiel(?:le)?|oficial|ufficiale)\s*[\)\]]',
    r'[\(\[]\s*(?:paroles|letra|testo)\s*[\)\]]',
    r'\(\s*\d{2,4}\s*k?\s*\)',                 # (128k), (320)
    r'\blyrics?(?:\s+medium)?\b',              # "Lyrics Medium" left in the name
    r'\bofficial\s+(?:music\s+)?(?:audio|video)\b',
    r'\s-mc$',                                 # download-site suffix
    r'[\(\[]\s*audio\s*[\)\]]',           # a bare (audio) marker
    r'(?<!\S)(?:hq|hd|4k)(?!\S)',              # a bare quality marker
    r'\s+-\s+(?:copy|copie|kopie|copia)(?:\s*\(\d+\))?\s*$',  # Windows "- Copy" duplicates
    r'\s\(\d\)\s*$',                           # Windows "(1)" duplicates
]
_NOISE = [re.compile(p, re.I) for p in _NOISE_PATTERNS]
_OTHER_SEPARATOR = re.compile(r'\s*[–—]\s*|\s+-{2,}\s+|\s+[~|]\s+')
_ONE_SIDED_SEPARATOR = re.compile(r'(?<=[^\W_])- (?=\S)|(?<=\S) -(?=[^\W_])')
_WORD = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)*")
_DOWNLOAD_ID = re.compile(r'(?<![\w-])[A-Za-z0-9_-]{11}(?![\w-])')


@dataclass(frozen=True)
class ParsedName:
    original: str
    artist: str
    title: str
    featured: tuple = ()
    track_number: int | None = None
    disc_number: int | None = None
    version_terms: tuple = ()
    extension: str = ''
    removed: tuple = field(default=())


def _strip_extensions(name: str) -> tuple[str, str]:
    stem, extension = name, ''
    while True:
        lower = stem.lower()
        match = next((ext for ext in AUDIO_EXTENSIONS if lower.endswith(ext)), None)
        if not match:
            break
        extension = extension or match
        stem = stem[:-len(match)]
    return stem, extension


def _is_download_id(token: str) -> bool:
    return bool(re.search(r'\d', token) and re.search(r'[A-Za-z]', token) and len(token) == 11)


def parse_filename(name: str) -> ParsedName:
    removed: list[str] = []
    stem, extension = _strip_extensions(unicodedata.normalize('NFC', name))
    for hit in _WEBSITE.findall(stem):         # before dots can be read as spaces
        removed.append(hit.strip())
    stem = _WEBSITE.sub(' ', stem)
    spaced_by_us = ' ' not in stem.strip()     # the name used _ . or + instead of spaces
    text = re.sub(r'_+', ' ', stem)
    if ' ' not in text.strip():
        text = text.replace('+', ' ')
        text = re.sub(r'(?<=[^\W\d_])\.|\.(?=[^\W\d_])', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip()

    track = disc = None
    for pattern in (_LEADING_DISC_TRACK, _LEADING_BRACKETED_TRACK, _LEADING_DASHED_TRACK, _LEADING_TRACK):
        match = pattern.match(text)
        if match:
            if pattern is _LEADING_DISC_TRACK:
                disc, track = int(match.group(1)), int(match.group(2))
            else:
                track = int(match.group(1))
            text = text[match.end():]
            break

    text = _OTHER_SEPARATOR.sub(' - ', text)
    for pattern in _NOISE:
        for hit in pattern.findall(text):
            removed.append(hit.strip())
        text = pattern.sub(' ', text)
    for hit in _HANDLE.findall(text):
        removed.append(hit)
    text = _HANDLE.sub(' ', text)

    tokens = []
    for token in text.split(' '):
        if _is_download_id(token):
            removed.append(token)
            continue
        tokens.append(token)
    text = re.sub(r'\s+', ' ', ' '.join(tokens)).strip(' -,')

    if ' - ' not in text:                      # "Artist- Title", "Artist -Title"
        text = _ONE_SIDED_SEPARATOR.sub(' - ', text, count=1)
    if ' - ' not in text and spaced_by_us and text.count('-') == 1:
        text = text.replace('-', ' - ')        # "Artist_Name-Song_Title"

    featured: list[str] = []
    feature = _FEATURE.search(text)
    if feature:
        removed.append(feature.group(0).strip())
        featured.extend(_split_credits(feature.group(1)))
        text = text[:feature.start()] + ' ' + text[feature.end():]

    text = re.sub(r'\(\s*\)|\[\s*\]', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip(' -,')
    text = re.sub(r'\(\s+', '(', text)
    text = re.sub(r'\s+\)', ')', text)
    text = re.sub(r'\s*\(\s*$', '', text).strip()

    artist, title = '', text
    lead = re.match(r'(0\d{1,2}) - (?=\S)', text)       # "07 - Title": a zero-padded number is a track, never an artist
    if track is None and lead:
        track, text = int(lead.group(1)), text[lead.end():]
        title = text
    if ' - ' in text:
        left, right = text.split(' - ', 1)
        if track is None and left.strip().isdigit() and len(left.strip()) <= 3 and ' - ' in right:
            track = int(left)                  # "01 - Artist - Title"
            left, right = right.split(' - ', 1)
        artist, title = left.strip(), right.strip()
        credits = _split_credits(artist)
        if len(credits) > 1:
            artist = credits[0]
            featured.extend(credits[1:])
        if artist.isupper() and any(c.isalpha() for c in artist):
            artist = ' '.join(w.capitalize() for w in artist.split(' '))
    if title.isupper() and len(title.split()) >= 2:   # "LAST LAST" -> "Last Last"; a lone "DNA" is left alone
        title = _WORD.sub(lambda m: m.group(0).capitalize(), title)

    return ParsedName(
        original=name, artist=artist, title=title, featured=tuple(dict.fromkeys(featured)),
        track_number=track, disc_number=disc, version_terms=tuple(sorted(characteristics(title))), extension=extension,
        removed=tuple(dict.fromkeys(r for r in removed if r)))


def _split_credits(text: str) -> list[str]:
    parts = re.split(r',|&|\band\b|\s+x\s+', text, flags=re.I)
    return [p.strip(' ,') for p in parts if p.strip(' ,')]


# Comparison and levels live in fallback_scoring; re-exported here for callers.
from meloshelf.domain.fallback_scoring import (ACOUSTICALLY_MATCHED, CATALOG_MATCHED, LEVELS, METADATA_SUGGESTED,  # noqa: E402
                                               UNIDENTIFIED, FallbackResult, auto_approvable, evaluate_fallback)
