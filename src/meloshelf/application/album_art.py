"""Album artwork, looked up for the album itself and labelled by how sure MeloShelf is.

confirmed  – the album's own embedded art, a cover the person chose, or the cover of a release the recognised
             recordings agree on. Only a confirmed cover is ever embedded in an organized copy.
plausible  – a catalogue search found an album with the same title and artist. Shown for the person to accept or
             ignore; never written to a file on its own.
missing    – nothing found (or the catalogue could not be asked).
"""
import hashlib
import json
import time

from meloshelf.domain.artists import canonical_key
from meloshelf.domain.metadata import credits_agree
from meloshelf.infrastructure.tag_writer import read_cover

RETRY_AFTER = 7 * 24 * 3600          # a catalogue that found nothing is not asked again for a week
MIN_SCORE = 90
_EXTENSION = {'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp'}


def _key(album: str, artist: str) -> str:
    return f'{canonical_key(album)}|{canonical_key(artist)}'


class AlbumArtService:
    def __init__(self, store, covers, cache, directory, *, search=None, clock=time.time):
        self.store, self.covers, self.cache = store, covers, cache
        self.directory, self.search, self.clock = directory, search, clock

    # ── looking up ───────────────────────────────────────────────────────

    def lookup(self, album: str, artist: str, paths=(), *, network: bool = True) -> dict:
        album, artist = (album or '').strip(), (artist or '').strip()
        if not album:
            return {'state': 'missing', 'source': ''}
        held = self.covers.cover(album, artist)
        if held:                                   # a cover the person chose, or a verified release's cover
            return {'state': 'confirmed', 'source': 'coverartarchive', 'content_type': held[0], 'data': held[1]}
        for path in paths:
            embedded = read_cover(path)
            if embedded:
                return {'state': 'confirmed', 'source': 'embedded', 'content_type': embedded[0], 'data': embedded[1]}
        return self._suggest(album, artist, network)

    def _suggest(self, album: str, artist: str, network: bool = True) -> dict:
        if self.search is None:
            return {'state': 'missing', 'source': ''}
        key = 'album_art_search:' + _key(album, artist)
        remembered = self.store.get_setting(key, None)
        if isinstance(remembered, dict) and self.clock() - remembered.get('at', 0) < RETRY_AFTER:
            group = remembered.get('group_id') or ''
        elif not network:
            return {'state': 'missing', 'source': ''}
        else:
            try:
                hits = self.search(album, artist) or []
            except Exception:                      # offline, rate limited, malformed: the cover stays missing
                return {'state': 'missing', 'source': ''}
            group = next((h['group_id'] for h in hits if self._matches(h, album, artist)), '')
            self.store.set_setting(key, {'group_id': group, 'at': self.clock()})
        if not group:
            return {'state': 'missing', 'source': ''}
        image = self.cache.cover(group, group=True)
        if not image:
            return {'state': 'missing', 'source': ''}
        return {'state': 'plausible', 'source': 'musicbrainz_search', 'group_id': group,
                'content_type': image[0], 'data': image[1]}

    @staticmethod
    def _matches(hit: dict, album: str, artist: str) -> bool:
        return (hit.get('score', 0) >= MIN_SCORE and canonical_key(hit.get('title', '')) == canonical_key(album)
                and credits_agree(artist, hit.get('artist', '')) and bool(hit.get('group_id')))

    # ── what happens to a found cover ───────────────────────────────────────

    def accept(self, album: str, artist: str) -> bool:
        """The person accepts the suggested cover: it becomes their own confirmed choice."""
        found = self._suggest(album, artist)
        if found['state'] != 'plausible':
            return False
        self.covers.set_manual(album, artist, found['content_type'], found['data'], note='accepted suggestion')
        return True

    def cover_for(self, decision, item) -> str:
        """A file path for the cover of a CONFIRMED album, to embed in a copy; '' otherwise."""
        if not decision.album:
            return ''
        paths = list((item or {}).get('paths') or [])
        row = (item or {}).get('row') or {}
        if row.get('path'):
            paths.append(row['path'])
        found = self.lookup(decision.album, decision.artist, paths)
        if found['state'] != 'confirmed':
            return ''
        extension = _EXTENSION.get(found['content_type'], 'jpg')
        target = self.directory / f"{hashlib.sha256(found['data']).hexdigest()[:32]}.{extension}"
        if not target.exists():
            self.directory.mkdir(parents=True, exist_ok=True)
            target.write_bytes(found['data'])
        return str(target)
