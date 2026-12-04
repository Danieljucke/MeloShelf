"""Writing image files so that a crash, a full disk or a second writer never leaves a half-written file under a real name.

The bytes go to a temporary file in the same folder (so the final move is on one volume) and are moved into place in one step.
A temporary file left behind by a crash is removed the next time that folder is written to, once it is old enough that no live
writer can still own it.
"""
import os
import tempfile
import time
from pathlib import Path

PREFIX = '.part-'
STALE_SECONDS = 3600
_cleaned: set = set()


def clean_partials(folder: Path, *, older_than: float = STALE_SECONDS, now: float | None = None) -> int:
    """Remove temporary files of an interrupted write. Returns how many were removed."""
    cutoff = (time.time() if now is None else now) - older_than
    removed = 0
    try:
        entries = list(Path(folder).glob(PREFIX + '*.tmp'))
    except OSError:
        return 0
    for entry in entries:
        try:
            if entry.stat().st_mtime <= cutoff:
                entry.unlink()
                removed += 1
        except OSError:
            pass
    return removed


def write_atomic(path: Path, data: bytes) -> None:
    """Write ``data`` to ``path`` all at once. An existing file with the same name is replaced in one step."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    marker = str(path.parent)
    if marker not in _cleaned:
        _cleaned.add(marker)
        clean_partials(path.parent)
    handle, temp = tempfile.mkstemp(dir=marker, prefix=PREFIX, suffix='.tmp')
    try:
        with os.fdopen(handle, 'wb') as out:
            out.write(data)
        os.replace(temp, path)
    except BaseException:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise
