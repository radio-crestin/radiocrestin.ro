"""Downloads a thumbnail of another site once. A placeholder image (or a
redirect to one) is removed from every song (services/song_thumbnail.py), and so
is a file deleted at its source; any other picture is copied into our bucket
(services/thumbnail_copies.py), and every song showing it shows our copy
instead."""

import hashlib
import ipaddress
import logging
import socket
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urljoin, urlsplit

import requests
from celery import shared_task
from django.db import transaction

from ..models import Songs, SongThumbnailChecks, StationsNowPlaying
from ..services.song_thumbnail import is_placeholder_image, is_placeholder_song_thumbnail
from ..services.thumbnail_copies import DOWNLOADED, download_url, store_copy

logger = logging.getLogger(__name__)

DOWNLOAD_TIMEOUT_SECONDS = 10
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_REDIRECTS = 3
# What an object storage (radio.co's S3) answers for a file it no longer has.
S3_ACCESS_DENIED = b'<Code>AccessDenied</Code>'


@dataclass(frozen=True)
class Download:
    content: Optional[bytes] = None  # the file, when it answered 200
    gone: bool = False  # deleted at its source: 404, 410, or S3's AccessDenied
    placeholder: bool = False  # it redirected to a station logo


@shared_task(queue='priority', ignore_result=True)
def copy_thumbnail(url: str, again: bool = False) -> None:
    """Records what `url` holds and copies it; `again` copies a URL copied
    before (when a larger size of it is asked for). A URL that cannot be
    downloaded is not recorded, so it is tried again when a station next
    reports it."""
    if not again and SongThumbnailChecks.objects.filter(DOWNLOADED, url=url).exists():
        return
    download = _download(download_url(url))
    if download.content is None and download_url(url) != url:
        download = _download(url)
    if not (download.content or download.gone or download.placeholder):
        return
    content = download.content or b''
    is_placeholder = download.placeholder or is_placeholder_image(content)
    sha256 = hashlib.sha256(content).hexdigest() if content else ''
    copy = store_copy(content, sha256) if content and not is_placeholder else None
    with transaction.atomic():
        previous_copy = SongThumbnailChecks.objects.filter(url=url).values_list('copy_url', flat=True).first()
        SongThumbnailChecks.objects.update_or_create(url=url, defaults={
            'sha256': sha256,
            'is_placeholder': is_placeholder,
            'copy_url': copy and copy.url,
            'width': copy and copy.width,
            'height': copy and copy.height,
            'source_bytes': len(content),  # 0: gone, or a redirect to a placeholder
            'copy_bytes': copy and copy.size,
        })
        if content and not is_placeholder and not copy:
            return  # not a picture: left as it is
        shown = copy.url if copy else None
        shown_before = {url, previous_copy} - {None, shown}
        songs = Songs.objects.filter(thumbnail_url__in=shown_before).update(thumbnail_url=shown)
        StationsNowPlaying.objects.filter(thumbnail_url__in=shown_before).update(thumbnail_url=shown)
        logger.info("Thumbnail %s on %d song(s) is now %s", url, songs, shown)


def _download(url: str) -> Download:
    """The file at `url`, following up to MAX_REDIRECTS redirects, each hop
    checked again; empty when a hop is not a public http(s) URL or the file
    does not answer 200 with at most MAX_IMAGE_BYTES."""
    for _ in range(MAX_REDIRECTS + 1):
        if is_placeholder_song_thumbnail(url):
            return Download(placeholder=True)
        if not _is_public_http_url(url):
            return Download()
        try:
            with requests.get(url, timeout=DOWNLOAD_TIMEOUT_SECONDS, stream=True,
                              allow_redirects=False) as response:
                if response.is_redirect:
                    url = urljoin(url, response.headers['location'])
                    continue
                if _is_gone(response):
                    return Download(gone=True)
                if response.status_code != 200:
                    return Download()
                content = response.raw.read(MAX_IMAGE_BYTES + 1, decode_content=True)
        except (requests.RequestException, OSError) as error:
            logger.info("Could not download thumbnail %s: %s", url, error)
            return Download()
        return Download(content=content) if 0 < len(content) <= MAX_IMAGE_BYTES else Download()
    return Download()


def _is_gone(response) -> bool:
    """True when the file was deleted at its source: 404, 410, or the
    AccessDenied an object storage answers for a file it no longer has."""
    if response.status_code in (404, 410):
        return True
    return response.status_code == 403 and S3_ACCESS_DENIED in response.raw.read(4096, decode_content=True)


def _is_public_http_url(url: str) -> bool:
    """True when `url` is http(s) and its host resolves only to public
    addresses. The URLs come from third-party metadata APIs, and the worker
    must not be made to request internal services."""
    try:
        parts = urlsplit(url)
        if parts.scheme not in ('http', 'https') or not parts.hostname:
            return False
        infos = socket.getaddrinfo(parts.hostname, parts.port)
    except (ValueError, UnicodeError, OSError):
        return False
    return all(ipaddress.ip_address(info[4][0]).is_global for info in infos)
