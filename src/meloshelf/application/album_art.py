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
RELEASE_TYPES = ('Album', 'EP', 'Single')
EXCLUDED_TYPES = {'Live', 'Compilation', 'Remix', 'DJ-mix', 'Mixtape/Street', 'Demo', 'Interview', 'Audiobook', 'Spokenword'}
_EXTENSION = {'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp'}


def _key(album: str, artist: str) -> str:
    return f'{canonical_key(album)}|{canonical_key(artist)}'


class AlbumArtService:
    def __init__(self, store, covers, cache, directory, *, search=None, clock=time.time):
        self.store, self.covers, self.cache = store, covers, cache
        self.directory, self.search, self.clock = directory, search, clock

    # ── looking up ───────────────────────────────────────────────────────

    def lookup(self, album: str, artist: str, paths=(), *, network: bool = True, year: str = '', check_held: bool = True) -> dict:
        album, artist = (album or '').strip(), (artist or '').strip()
        if not album:
            return {'state': 'missing', 'source': ''}
        held = self.covers.cover(album, artist) if check_held else None
        if held:                                   # a cover the person chose, or a verified release's cover
            return {'state': 'confirmed', 'source': 'coverartarchive', 'content_type': held[0], 'data': held[1]}
        for path in paths:
            embedded = read_cover(path)
            if embedded:
                return {'state': 'confirmed', 'source': 'embedded', 'content_type': embedded[0], 'data': embedded[1]}
        return self._catalogue(album, artist, network, str(year or '')[:4])

    @staticmethod
    def _year_of(date: str) -> str:
        return str(date or '')[:4]

    def _choose(self, hits: list, album: str, artist: str, year: str) -> dict:
        """The catalogue's answer for this album, judged only on evidence.

        confirmed - exactly one release group has the album's exact title, agrees with the artist, is an Album, EP or
                    Single with no live, compilation, remix or similar flag, and does not contradict the year in the tags.
        plausible - the artist and title match but the group or edition is uncertain (several equals, or no release type).
        Anything live, a compilation, a remix or from another year is ruled out: it is another release, not this album."""
        fits = []
        for h in hits:
            if h.get('score', 0) < MIN_SCORE or canonical_key(h.get('title', '')) != canonical_key(album) \
                    or not credits_agree(artist, h.get('artist', '')) or not h.get('group_id'):
                continue
            if set(h.get('secondary_types') or ()) & EXCLUDED_TYPES:
                continue
            when = self._year_of(h.get('first_release_date', ''))
            if year and when and year != when:
                continue
            fits.append(h)
        if not fits:
            return {'group_id': '', 'state': 'missing'}
        typed = [h for h in fits if h.get('primary_type') in RELEASE_TYPES]
        if len(fits) == 1 and typed:
            return {'group_id': fits[0]['group_id'], 'state': 'confirmed', 'primary_type': fits[0]['primary_type']}
        best = sorted(fits, key=lambda h: (-h.get('score', 0), h.get('first_release_date') or '9999'))[0]
        return {'group_id': best['group_id'], 'state': 'plausible', 'primary_type': best.get('primary_type', '')}

    def _catalogue(self, album: str, artist: str, network: bool = True, year: str = '') -> dict:
        if self.search is None:
            return {'state': 'missing', 'source': ''}
        key = 'album_art_search:' + _key(album, artist)
        remembered = self.store.get_setting(key, None)
        if isinstance(remembered, dict) and self.clock() - remembered.get('at', 0) < RETRY_AFTER \
                and (not year or remembered.get('year', year) == year):
            choice = remembered
        elif not network:
            return {'state': 'missing', 'source': ''}
        else:
            try:
                hits = self.search(album, artist) or []
            except Exception:                      # offline, rate limited, malformed: the cover stays missing, nothing is remembered
                return {'state': 'missing', 'source': ''}
            choice = {**self._choose(hits, album, artist, year), 'at': self.clock(), 'year': year}
            self.store.set_setting(key, choice)
        group = choice.get('group_id') or ''
        if not group:
            return {'state': 'missing', 'source': ''}
        image = self.cache.cover(group, group=True)
        if not image:
            return {'state': 'missing', 'source': ''}
        state = 'confirmed' if choice.get('state') == 'confirmed' else 'plausible'
        return {'state': state, 'source': 'musicbrainz_release_group' if state == 'confirmed' else 'musicbrainz_search',
                'group_id': group, 'content_type': image[0], 'data': image[1], 'primary_type': choice.get('primary_type', '')}

    def describe(self, album: str, artist: str, *, check_held: bool = True) -> dict:
        """State and attribution for display; reads only what is already cached. ``check_held=False`` skips the verified-release
        and chosen-cover lookup for callers that already know it."""
        found = self.lookup(album, artist, (), network=False, check_held=check_held)
        info = {'state': found['state'], 'source': found.get('source', '')}
        if found.get('group_id'):
            info.update(group_id=found['group_id'], provenance='coverartarchive',
                        source_url='https://musicbrainz.org/release-group/' + found['group_id'], primary_type=found.get('primary_type', ''))
        return info

    def enrich(self, pairs, *, should_cancel=lambda: False, on_progress=lambda done, total, counts: None) -> dict:
        """Look up many (album, artist, year) pairs one at a time. Each answer is cached as it arrives, so cancelling or a
        restart loses nothing and a second run only asks about what is still unknown."""
        counts = {'confirmed': 0, 'plausible': 0, 'missing': 0}
        total, done = len(pairs), 0
        for album, artist, year in pairs:
            if should_cancel():
                return {'done': done, 'total': total, 'counts': {**counts, 'suggested': counts['plausible']}, 'cancelled': True}
            state = self.lookup(album, artist, (), year=year)['state']
            counts[state] = counts.get(state, 0) + 1
            done += 1
            on_progress(done, total, dict(counts))
        return {'done': done, 'total': total, 'counts': {**counts, 'suggested': counts['plausible']}, 'cancelled': False}

    # ── what happens to a found cover ───────────────────────────────────────

    def accept(self, album: str, artist: str) -> bool:
        """The person accepts the suggested cover: it becomes their own confirmed choice."""
        found = self._catalogue(album, artist, False)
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
