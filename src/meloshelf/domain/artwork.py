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


def sniff_image(data: bytes) -> str | None:
    """The content type the bytes really are, or None."""
    for content_type, signatures in IMAGE_TYPES.items():
        if any(data.startswith(sig) for sig in signatures):
            return content_type
    return None
