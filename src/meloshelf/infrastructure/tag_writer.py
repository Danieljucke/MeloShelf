"""Writes metadata into an organized COPY. It is given a path in the destination and never sees the source.

Only the fields asked for are set, and only when they have a value; every other tag in the file is kept. A key written
with a leading ``+`` ("+tracknumber") is only FILLED IN: it is set when the copy has no value for it and left alone when it has
one, so what a verified release adds can never replace what a person or the file already says. A cover is
embedded only when the copy has no picture of its own. Any failure returns False: the engine then keeps the verified
copy and records that its tags were not written, instead of losing the file.
"""
import logging
from pathlib import Path

from meloshelf.infrastructure.tags import has_picture_frame

log = logging.getLogger(__name__)
FIELDS = ('title', 'artist', 'album', 'albumartist', 'tracknumber', 'discnumber', 'date')
FILL_FIELDS = FIELDS + ('isrc',)         # what a verified release may add to a file that lacks it


def _image_kind(data: bytes) -> str | None:
    if data[:3] == b'\xff\xd8\xff':
        return 'image/jpeg'
    if data[:8] == b'\x89PNG\r\n\x1a\n':
        return 'image/png'
    return None


def _embed(path: str, cover_path: str) -> None:
    data = Path(cover_path).read_bytes()
    kind = _image_kind(data)
    if kind is None or has_picture_frame(Path(path)):
        return
    suffix = Path(path).suffix.lower()
    if suffix == '.mp3':
        from mutagen.id3 import APIC, ID3, ID3NoHeaderError
        try:
            tags = ID3(path)
        except ID3NoHeaderError:
            tags = ID3()
        tags.add(APIC(encoding=3, mime=kind, type=3, desc='Cover', data=data))
        tags.save(path)
    elif suffix == '.flac':
        from mutagen.flac import FLAC, Picture
        audio = FLAC(path)
        picture = Picture()
        picture.type, picture.mime, picture.data = 3, kind, data
        audio.add_picture(picture)
        audio.save()
    elif suffix in ('.m4a', '.mp4'):
        from mutagen.mp4 import MP4, MP4Cover
        audio = MP4(path)
        audio['covr'] = [MP4Cover(data, imageformat=MP4Cover.FORMAT_JPEG if kind == 'image/jpeg' else MP4Cover.FORMAT_PNG)]
        audio.save()


def _split(tags: dict) -> tuple[dict, dict]:
    """({field: value} to set, {field: value} to fill in only), skipping empty values and unknown fields."""
    setting, filling = {}, {}
    for key, value in (tags or {}).items():
        text = str(value or '').strip()
        if not text:
            continue
        if key in FIELDS:
            setting[key] = text
        elif key.startswith('+') and key[1:] in FILL_FIELDS:
            filling[key[1:]] = text
    return setting, filling


def _fill(audio, filling: dict) -> None:
    for key, value in filling.items():
        try:
            if key in audio and any(str(v).strip() for v in audio[key]):
                continue                                     # the file already says something: it is kept
            audio[key] = value
        except (KeyError, ValueError, TypeError):
            continue                                         # a format that has no such field simply goes without it


def write_tags(path: str, tags: dict, cover_path: str = '') -> bool:
    try:
        setting, filling = _split(tags)
        wanted = {**filling, **setting}
        if wanted:
            if Path(path).suffix.lower() == '.mp3':
                from mutagen.easyid3 import EasyID3
                from mutagen.id3 import ID3NoHeaderError
                try:
                    audio = EasyID3(path)
                except ID3NoHeaderError:
                    audio = EasyID3()
                for key, value in setting.items():
                    audio[key] = value
                _fill(audio, filling)
                audio.save(path)
            else:
                from mutagen import File
                audio = File(path, easy=True)
                if audio is None:
                    return False
                if audio.tags is None:
                    audio.add_tags()
                for key, value in setting.items():
                    audio[key] = value
                _fill(audio, filling)
                audio.save()
        if cover_path:
            _embed(path, cover_path)
        return True
    except Exception as exc:                  # tagging must never lose the copy: report and let the engine record it
        log.info('tags not written (%s)', type(exc).__name__)
        return False


RESTORED = ('title', 'artist', 'album')


def restore_tags(path: str, values: dict) -> bool:
    """Set title, artist and album to exactly these values; an empty value removes the field. Used to put back what a
    save overwrote. Unlike write_tags, which only sets what it is given, this can clear a field. Failure returns False."""
    try:
        wanted = {key: str(values.get(key) or '').strip() for key in RESTORED}
        mp3 = Path(path).suffix.lower() == '.mp3'
        if mp3:
            from mutagen.easyid3 import EasyID3
            from mutagen.id3 import ID3NoHeaderError
            try:
                audio = EasyID3(path)
            except ID3NoHeaderError:
                audio = EasyID3()
        else:
            from mutagen import File
            audio = File(path, easy=True)
            if audio is None:
                return False
            if audio.tags is None:
                audio.add_tags()
        for key, value in wanted.items():
            if value:
                audio[key] = value
            elif key in audio:
                del audio[key]
        if mp3:
            audio.save(path)
        else:
            audio.save()
        return True
    except Exception as exc:
        log.info('tags not restored (%s)', type(exc).__name__)
        return False


def read_cover(path: str):
    """(content_type, bytes) of the picture a file carries, or None. Reading only; never writes.
    Only real JPEG or PNG bytes within the size limit are returned, with their real type."""
    from meloshelf.infrastructure.embedded_art import read_embedded_art
    return read_embedded_art(path)
