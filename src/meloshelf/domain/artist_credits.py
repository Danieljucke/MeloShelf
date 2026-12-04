"""MusicBrainz artist credits as plain data. Pure: no I/O."""
import re

_MBID = re.compile(r'^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$', re.I)


def parse_artist_credits(payload) -> tuple[dict, ...]:
    """The ``artist-credit`` list of a MusicBrainz entity, in order. ``name`` is the name as credited, ``artist_name`` the
    artist's own name. An ID that is not a valid MBID is dropped (the name is kept); entries without a name are ignored."""
    out = []
    for item in (payload.get('artist-credit') or []) if isinstance(payload, dict) else []:
        if not isinstance(item, dict):
            continue
        artist = item.get('artist') if isinstance(item.get('artist'), dict) else {}
        name = str(item.get('name') or artist.get('name') or '').strip()
        if not name:
            continue
        mb_id = str(artist.get('id') or '')
        out.append({'name': name, 'artist_name': str(artist.get('name') or name).strip(),
                    'mb_artist_id': mb_id.lower() if _MBID.fullmatch(mb_id) else '',
                    'joinphrase': str(item.get('joinphrase') or '')})
    return tuple(out)
