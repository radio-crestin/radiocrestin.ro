"""Our own copy of every thumbnail another site serves us.

Station metadata names song covers on other sites (aripisprecer.ro, radio.co,
iTunes, ...), and playlist items name YouTube or Unsplash pictures. Each URL is
downloaded once (tasks/copy_thumbnail.py) and kept in our public bucket, so the
apps never depend on the other site again. The copy keeps the picture's full
size, up to 2048 px (a cover is never shown larger), and is compressed: WebP at
quality 90, unless that is not at least 10% smaller than the original file,
which is then kept as it is. It is named by the original's SHA-256, so a
picture sent under several URLs is stored once. The CDN serves it by its path
in the bucket and resizes it (utils/cdn_proxy.py).
"""
import functools
import io
import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlsplit

from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Q
from PIL import Image, ImageOps

from superapp.apps.storage.config import get_public_storage

from ..models import SongThumbnailChecks
from ..utils.cdn_proxy import bucket_path

FOLDER = 'thumbnails'
MAX_SIDE = 2048  # no app shows a cover larger: Now Playing on a 4K TV is 920 px
MAX_PIXELS = 40_000_000  # checked before decoding: a small file must not decode into gigabytes
WEBP_QUALITY = 90
KEEP_ORIGINAL_UNLESS = 0.9  # WebP must be under 90% of the original's size to replace it
READABLE_FORMATS = {'JPEG', 'MPO', 'PNG', 'WEBP', 'GIF', 'AVIF'}
KEPT_AS_THEY_ARE = {'JPEG': 'jpg', 'PNG': 'png', 'WEBP': 'webp'}  # formats the CDN reads
EXIF_ORIENTATION = 0x0112
# iTunes names the size it serves in the URL (.../100x100bb.jpg); covers are asked of it this large.
ITUNES_SIZE = re.compile(r'/\d+x\d+bb\.(jpe?g|png|webp)$')
ITUNES_COVER_SIDE = 600

# Checks never to download again: a placeholder, or a file this copying code
# downloaded (copied, not a picture, or deleted at its source: 0 bytes). A check
# made before copies existed has no source_bytes: downloaded again, it gets its copy.
DOWNLOADED = Q(is_placeholder=True) | Q(source_bytes__isnull=False)


@dataclass(frozen=True)
class Compressed:
    content: bytes
    extension: str
    width: int
    height: int


@dataclass(frozen=True)
class StoredCopy:
    url: str
    width: int
    height: int
    size: int


def is_remote(url: Optional[str]) -> bool:
    """True for an http(s) URL of another site than our bucket."""
    return bool(url) and url.startswith(('http://', 'https://')) and not bucket_path(url)


def download_url(url: str) -> str:
    """The URL to download for the thumbnail at `url`: an iTunes cover at
    ITUNES_COVER_SIDE px, whatever size its URL names."""
    if not (urlsplit(url).hostname or '').endswith('.mzstatic.com'):
        return url
    return ITUNES_SIZE.sub(rf'/{ITUNES_COVER_SIDE}x{ITUNES_COVER_SIDE}bb.\1', url)


def compress(original: bytes) -> Optional[Compressed]:
    """`original` as we keep it, or None when it is not a picture we read."""
    try:
        with Image.open(io.BytesIO(original)) as image:
            if image.format not in READABLE_FORMATS or image.width * image.height > MAX_PIXELS:
                return None
            image.load()
            webp = _as_webp(image)
            keep_as = KEPT_AS_THEY_ARE.get(image.format)
            upright = image.getexif().get(EXIF_ORIENTATION, 1) == 1
            if (keep_as and upright and max(image.size) <= MAX_SIDE
                    and len(webp.content) >= KEEP_ORIGINAL_UNLESS * len(original)):
                return Compressed(original, keep_as, *image.size)
            return webp
    except (OSError, ValueError, Image.DecompressionBombError):  # Pillow's errors for a broken file
        return None


def _as_webp(image: Image.Image) -> Compressed:
    """`image` upright, at most MAX_SIDE, as WebP. Its colour profile is kept
    (a CMYK one does not fit the RGB result)."""
    profile = image.info.get('icc_profile') if image.mode != 'CMYK' else None
    has_alpha = image.mode in ('RGBA', 'LA', 'PA') or 'transparency' in image.info
    picture = ImageOps.exif_transpose(image).convert('RGBA' if has_alpha else 'RGB')
    picture.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    picture.save(buffer, 'WEBP', quality=WEBP_QUALITY, method=6, icc_profile=profile)
    return Compressed(buffer.getvalue(), 'webp', *picture.size)


@functools.cache
def _bucket():
    """Our public bucket, made once: each new storage builds its own S3 client
    (~0.5 s of CPU). Its connections are per thread, so threads may share it."""
    return get_public_storage()


def store_copy(original: bytes, sha256: str) -> Optional[StoredCopy]:
    """Our compressed copy of `original` in the public bucket (uploaded unless
    it is there already), or None when it is not a picture we read."""
    compressed = compress(original)
    if compressed is None:
        return None
    storage = _bucket()
    name = f'{FOLDER}/{sha256}.{compressed.extension}'
    if not storage.exists(name):
        name = storage.save(name, ContentFile(compressed.content))
    return StoredCopy(storage.url(name), compressed.width, compressed.height, len(compressed.content))


def copy_of(url: Optional[str]) -> Optional[str]:
    """Our copy of the picture at `url`, or `url` itself while there is none."""
    if not is_remote(url):
        return url
    copy_url = SongThumbnailChecks.objects.filter(url=url).values_list('copy_url', flat=True).first()
    return copy_url or url


def copy_thumbnail_later(url: Optional[str]) -> None:
    """Copies a remote thumbnail not downloaded yet, once the current
    transaction commits, so the report or save that named it is not delayed."""
    from ..tasks.copy_thumbnail import copy_thumbnail  # it imports this module

    if is_remote(url) and not SongThumbnailChecks.objects.filter(url=url).exists():
        transaction.on_commit(lambda: copy_thumbnail.delay(url))
