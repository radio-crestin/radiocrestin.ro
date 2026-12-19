"""The theme's static files, versioned by their content.

Projects serve static files under their own names (whitenoise's CompressedStaticFilesStorage, no hashed copies), and a
browser may keep the old stylesheet after a rebuild. `versioned(path)` is the file's URL plus `?v=` and the first
twelve hex digits of its content's SHA-256, read once per process and file (and again when its size or time changes);
a storage that hashes names itself (a URL with the hash already in it) is left as it is.
"""

from __future__ import annotations

import hashlib
import os
from functools import lru_cache

from django.contrib.staticfiles import finders
from django.templatetags.static import static


@lru_cache(maxsize=64)
def _digest(location: str, size: int, mtime: float) -> str:  # noqa: ARG001 - size and mtime are the cache key
    sha = hashlib.sha256()
    with open(location, "rb") as file:
        for chunk in iter(lambda: file.read(65536), b""):
            sha.update(chunk)
    return sha.hexdigest()[:12]


def version(path: str) -> str:
    """The first twelve hex digits of the static file's SHA-256, "" when no finder has it."""
    location = finders.find(path)
    if not location or isinstance(location, list):
        return ""
    try:
        stat = os.stat(location)
    except OSError:
        return ""
    return _digest(location, stat.st_size, stat.st_mtime)


def versioned(path: str) -> str:
    url = static(path)
    digest = version(path)
    if not digest or "?" in url or digest[:8] in url:
        return url
    return f"{url}?v={digest}"
