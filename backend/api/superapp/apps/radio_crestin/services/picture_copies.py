"""Our own copy of every TV picture another site serves: the background pictures and the daily
verse's picture.

Each picture is downloaded once, at most 3840 px wide (images.unsplash.com sizes it on request), and
kept in our public bucket under its SHA-256 (tasks/copy_picture.py, `manage.py copy_pictures`). The apps
then get it from our CDN, which resizes it (utils/cdn_proxy.py); until the copy exists they get the
picture from its own site, as before.
"""
import hashlib
import io
from typing import Optional
from urllib.parse import urlencode, urlsplit

from django.core.files.base import ContentFile
from PIL import Image

from superapp.apps.storage.config import get_public_storage

from ..utils.cdn_proxy import proxy_image_url

FOLDER = 'background-images'
MAX_WIDTH = 3840  # a 4K TV's width; the CDN serves up to this
MAX_PIXELS = 40_000_000  # checked before decoding: a small file must not decode into gigabytes
KEPT_FORMATS = {'JPEG': 'jpg', 'PNG': 'png', 'WEBP': 'webp'}  # formats the CDN reads
# What an app that does not size our CDN's pictures gets: a 1080p screen's width. Newer apps ask for
# their own screen's width (`w`).
SHOWN_WIDTH = 1920
SHOWN_QUALITY = 80


def download_url(url: str) -> str:
    """Where to download `url` from: an Unsplash picture at MAX_WIDTH, any other as it is."""
    parts = urlsplit(url)
    if parts.hostname != 'images.unsplash.com':
        return url
    base = url.split('?', 1)[0]
    return f"{base}?{urlencode({'w': MAX_WIDTH, 'q': 85, 'fm': 'jpg'})}"


def store_copy(content: bytes) -> Optional[str]:
    """Keeps `content` in our bucket (once: it is named by its SHA-256) and returns its URL there, or
    None when it is not a picture the CDN reads."""
    try:
        with Image.open(io.BytesIO(content)) as image:
            if image.width * image.height > MAX_PIXELS:
                return None
            extension = KEPT_FORMATS.get(image.format)
    except (OSError, ValueError, Image.DecompressionBombError):
        return None
    if not extension:
        return None
    name = f"{FOLDER}/{hashlib.sha256(content).hexdigest()}.{extension}"
    storage = get_public_storage()
    if not storage.exists(name):
        storage.save(name, ContentFile(content))
    return storage.url(name)


def copy_picture(url: str) -> Optional[str]:
    """Downloads the picture at `url` and keeps it; its URL in our bucket, or None when it could not
    be downloaded or is not a picture (tried again later)."""
    # The thumbnail copier's download: public addresses only, no redirects, size-limited.
    from ..tasks.copy_thumbnail import _download

    content = _download(download_url(url))
    return store_copy(content) if content else None


def shown_url(original: str, copy: str) -> str:
    """The picture's URL the apps get: our copy on the CDN, or the original while there is none."""
    if not copy:
        return original
    return proxy_image_url(copy, width=SHOWN_WIDTH, quality=SHOWN_QUALITY, format='webp') or original
