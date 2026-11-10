"""HTTP-facing logic for album covers. Every write is explicit; the server validates it."""
import base64
import binascii
from urllib.parse import urlencode

from meloshelf.application.artist_photos import PhotoError


def manual(server, payload: dict) -> tuple[int, dict]:
    try:
        data = base64.b64decode(payload.get('data') or '', validate=True)
    except (binascii.Error, ValueError):
        return 400, {'error': 'The image data is not valid base64.'}
    try:
        event = server.covers.set_manual(payload.get('album'), payload.get('artist'), payload.get('content_type'),
                                         data, note=str(payload.get('note') or ''))
    except PhotoError as exc:
        return 400, {'error': str(exc)}
    return 200, {'saved': True, 'event_id': event}


def clear(server, payload: dict) -> tuple[int, dict]:
    try:
        return 200, {'saved': True, 'event_id': server.covers.clear_manual(payload.get('album'), payload.get('artist'))}
    except PhotoError as exc:
        return 400, {'error': str(exc)}


def undo(server, payload: dict) -> tuple[int, dict]:
    event_id = payload.get('event_id')
    if type(event_id) is not int:
        return 400, {'error': 'event_id must be an integer'}
    try:
        return 200, {'saved': True, 'event_id': server.covers.undo(event_id)}
    except PhotoError as exc:
        return 400, {'error': str(exc)}


def annotate(server, albums: list[dict]) -> list[dict]:
    """Add each album's cover state; a URL only where a cover applies (verified release or a person's choice)."""
    pairs = [(a['title'], a.get('artist') or '') for a in albums]
    summaries = server.covers.summaries(pairs)
    for album, pair in zip(albums, pairs):
        cover = dict(summaries[pair])
        if cover.pop('has_cover'):
            cover['has_cover'] = True
            cover['url'] = '/api/album-cover?' + urlencode({'album': pair[0], 'artist': pair[1]})
        album['cover'] = cover
    return albums
