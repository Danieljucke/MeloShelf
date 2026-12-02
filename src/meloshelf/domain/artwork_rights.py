"""What may be done with an image, kept apart from whether it is the right image. Pure: no I/O.

Two independent questions:

* IDENTITY: is this the right artist or album? confirmed (a verified MusicBrainz identity, a person's own choice) or suggested
  (it may match; a person must confirm) or missing (nothing found).
* RIGHTS: may it be shown, and may it be written into a music file? A person accepting a provider's image settles the first
  question only: it grants no right to redistribute or embed what the provider supplied.

``usage_state`` combines them for one purpose into the four states the interface and the reports use:
CONFIRMED, SUGGESTED, MISSING, RESTRICTED.

What the providers' own pages say (checked 2026-12-02):
* Cover Art Archive: "All images are copyrighted by their respective copyright owners" (coverartarchive.org). No licence is
  granted. MeloShelf (before 0.4) wrote the cover of a VERIFIED release into the person's own organized copy, as taggers do; that is a
  convention, not a licence, so it is now an explicit setting that is off by default (embed_covers).
* Wikimedia Commons: each file carries its own licence and author; only CC0, public domain, CC BY and CC BY-SA are accepted
  (domain.artwork.license_acceptable). Photographs are never written into music files by MeloShelf.
* Fanart.tv: community artwork, personal non-commercial use, the site and images to be credited (art_sources docstring); display only.
* TheAudioDB: fan-created artwork with no licence stated; display only.
"""
from dataclasses import dataclass

CONFIRMED, SUGGESTED, MISSING, RESTRICTED = 'confirmed', 'suggested', 'missing', 'restricted'
USAGE_STATES = (CONFIRMED, SUGGESTED, MISSING, RESTRICTED)

# Writing a Cover Art Archive cover into an organized copy rests on convention, not on a provider's terms, so it is OFF unless the
# person switches "Write covers into my organized copies" on (setting ``embed_covers``). Showing covers never depends on it.


@dataclass(frozen=True)
class Rights:
    display: bool
    embed: bool
    basis: str

    def as_dict(self) -> dict:
        return {'display': self.display, 'embed': self.embed, 'basis': self.basis}


_DISPLAY_ONLY = {
    'fanart.tv': 'fanart.tv community artwork: personal, non-commercial use; credit required; copyright stays with its authors',
    'theaudiodb': 'TheAudioDB fan-created artwork: no licence stated',
}


def rights_for(provider: str, *, origin: str = '', accepted: bool = False, embed_covers: bool = False) -> Rights:
    """The rights attached to an image from ``provider``.

    ``origin`` tells a verified release's own cover ('release') from a release group's (edition unknown, 'group').
    ``accepted`` is a person's acceptance of a provider's image: their choice, not a licence, so the provider's rights stay.
    ``embed_covers`` is the person's explicit switch for writing Cover Art Archive covers into their own copies."""
    if provider == 'user':
        return Rights(True, True, "the person's own image")
    if provider == 'embedded':
        return Rights(True, True, "already inside the person's own file")
    if provider == 'coverartarchive':
        if origin == 'group':
            return Rights(True, False, 'the edition is not known: shown as a suggestion, not written into files')
        return Rights(True, embed_covers,
                      'copyrighted by its owners (Cover Art Archive grants no licence); ' +
                      ("written into the person's own copy only because they switched that on" if embed_covers else
                       'shown, not written into files unless the person switches that on'))
    if provider == 'wikimedia':
        return Rights(True, False, 'shown with its licence and author; photographs are never written into files')
    if provider in _DISPLAY_ONLY:
        return Rights(True, False, _DISPLAY_ONLY[provider] + ('; accepting it does not grant embedding' if accepted else ''))
    return Rights(False, False, 'the source is not recognised, so nothing is shown or written')


def usage_state(identity: str, rights: Rights, purpose: str = 'display') -> str:
    """CONFIRMED / SUGGESTED / MISSING / RESTRICTED for one purpose ('display' or 'embed').

    identity is the album's or artist's own state: 'confirmed', 'suggested' (also 'plausible') or 'missing'. A missing image stays
    missing; an image the rights do not allow for this purpose is RESTRICTED however sure the identity is."""
    if identity in ('missing', '', None):
        return MISSING
    allowed = rights.embed if purpose == 'embed' else rights.display
    if not allowed:
        return RESTRICTED
    return CONFIRMED if identity == 'confirmed' else SUGGESTED
