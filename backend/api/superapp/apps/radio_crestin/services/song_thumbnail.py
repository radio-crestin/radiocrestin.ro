"""Rejects song thumbnails that are a station's logo, not the song's cover.

A song is one row per name and artist, shared by every station that plays
it, so the thumbnail stored on it is shown on all of them. Some metadata
APIs send their station's logo for a song they have no cover for: stored on
the song, Aripi Spre Cer's logo was shown for Radio Armonia's songs on
2026-10-13. Without a thumbnail, clients show the playing station's logo.

A logo sent under one fixed URL is rejected by its URL. One sent under a
URL per song ("VA INST" covers) is recognised by its file: each URL is
downloaded once (tasks/copy_thumbnail.py) and compared with the files
in assets/placeholder_thumbnails/. Any other picture is copied into our
bucket (services/thumbnail_copies.py), and songs store our copy's URL.
"""

import functools
import hashlib
import re
from typing import Optional
from urllib.parse import urlsplit

from django.conf import settings

from ..models import SongThumbnailChecks
from ..utils.cdn_proxy import bucket_path

PLACEHOLDER_IMAGES_DIR = settings.BASE_DIR / 'assets' / 'placeholder_thumbnails'
_IMAGE_SUFFIXES = frozenset({'.gif', '.jpeg', '.jpg', '.png', '.webp'})


def is_placeholder_song_thumbnail(url: Optional[str]) -> bool:
    """True for a URL that names a station logo instead of a song cover."""
    if not url:
        return False
    parts = urlsplit(url.strip())
    host = (parts.hostname or '').casefold()
    path = parts.path.casefold()
    file_name = path.rsplit('/', 1)[-1]
    # Aripi Spre Cer's logo, under every category (general/, instrumental/).
    if host.endswith('aripisprecer.ro') and file_name == 'na.png':
        return True
    # radio.co sends the station's logo as the artwork of a bare track.
    if host == 'images.radio.co' and path.startswith('/station_logos/'):
        return True
    # AzuraCast's station default art, where the art URL of a song without a
    # cover redirects (Radio Elroi's /api/station/radio_elroi/art/<id>).
    if re.match(r'/static/uploads/[^/]+/album_art\.', path):
        return True
    # Radio Filadelfia's logo, which its API also sends as a bare file name.
    return file_name.startswith('no_cover_image.')


def clean_song_thumbnail_url(url: Optional[str]) -> Optional[str]:
    """`url` stripped, or None when it is empty, a station logo, or no web address: Radio Filadelfia's API sends
    only a file's name ("Passion - You Found Me (Live).jpg"), which shows as a broken picture."""
    if url is None or is_placeholder_song_thumbnail(url):
        return None
    url = url.strip()
    return url if re.match(r'https?://', url, re.IGNORECASE) else None


@functools.cache
def _placeholder_image_hashes() -> frozenset[str]:
    return frozenset(
        hashlib.sha256(path.read_bytes()).hexdigest()
        for path in PLACEHOLDER_IMAGES_DIR.iterdir()
        if path.suffix.casefold() in _IMAGE_SUFFIXES
    )


def is_placeholder_image(content: bytes) -> bool:
    """True when `content` is byte-identical to a placeholder image."""
    return hashlib.sha256(content).hexdigest() in _placeholder_image_hashes()


def screen_song_thumbnail_url(url: Optional[str]) -> Optional[str]:
    """`url` cleaned, and our copy of it once there is one; None when its URL
    or a past check of its file shows it is a station logo or deleted at its
    source (tasks/copy_thumbnail.py records no bytes for it)."""
    url = clean_song_thumbnail_url(url)
    if not url or bucket_path(url):
        return url
    check = SongThumbnailChecks.objects.filter(url=url).values(
        'is_placeholder', 'copy_url', 'source_bytes').first()
    if check is None:
        return url
    if check['is_placeholder'] or check['source_bytes'] == 0:
        return None
    return check['copy_url'] or url
