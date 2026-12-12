"""Image URLs on our CDN (cdn.radiocrestin.ro, the image proxy in backend/image_proxy/).

A file of our public bucket is served by its path in the bucket, unsigned:
https://cdn.radiocrestin.ro/thumbnails/<sha256>.webp?w=250&f=webp. An image still on
another site (a song cover not copied yet, services/thumbnail_copies.py) is fetched by
the CDN from a URL the backend signs: https://cdn.radiocrestin.ro/?url=<source>&sig=<HMAC>.
"""
import functools
import hashlib
import hmac
from typing import Optional
from urllib.parse import urlencode
from django.conf import settings

from superapp.apps.storage.config import get_public_storage


CDN_BASE_URL = "https://cdn.radiocrestin.ro"


def get_cdn_signing_secret() -> str:
    return getattr(settings, "CDN_SIGNING_SECRET", "")


def sign_url(url: str) -> str:
    """Generate HMAC-SHA256 signature for a URL."""
    secret = get_cdn_signing_secret()
    if not secret:
        return ""
    return hmac.new(secret.encode(), url.encode(), hashlib.sha256).hexdigest()


@functools.cache
def public_bucket_url() -> str:
    """Where our public bucket's files are (the CDN's BUCKET_BASE_URL); a local
    path without S3."""
    return get_public_storage().url('')


def bucket_path(url: Optional[str]) -> Optional[str]:
    """The path of `url` in our public bucket, or None for a file elsewhere."""
    base = public_bucket_url()
    if url and base.startswith('https://') and url.startswith(base) and len(url) > len(base):
        return url[len(base):]
    return None


def cdn_file_url(url: Optional[str]) -> Optional[str]:
    """A file of our public bucket (an HLS playlist, a video, a sound) as our CDN
    serves it, unchanged and cached for a year; any other URL as it is."""
    path = bucket_path(url)
    return f"{CDN_BASE_URL}/{path}" if path else url


def proxy_image_url(
    url: str | None,
    *,
    width: Optional[int] = None,
    height: Optional[int] = None,
    format: Optional[str] = None,
    quality: Optional[int] = None,
    max_age: Optional[int] = None,
) -> str | None:
    """`url` served by our CDN, resized and converted as asked.

    Args:
        url: The image: a file of our public bucket, or a remote image.
        width: Resize width (max 2048).
        height: Resize height (max 2048).
        format: Output format — webp, avif, jpeg, png.
        quality: Output quality 1-100.
        max_age: Client-side Cache-Control max-age in seconds.

    Returns a remote URL as it is when CDN signing is not configured.
    """
    if not url:
        return url

    # Only proxy valid URLs — bare filenames (e.g. "Song Name.jpg") cause CDN 400 errors
    if not url.startswith("http://") and not url.startswith("https://"):
        return None

    params = {}
    if width:
        params["w"] = width
    if height:
        params["h"] = height
    if format:
        params["f"] = format
    if quality:
        params["q"] = quality
    if max_age is not None:
        params["max_age"] = max_age

    path = bucket_path(url)
    if path:
        query = urlencode(params)
        return f"{CDN_BASE_URL}/{path}" + (f"?{query}" if query else "")

    secret = get_cdn_signing_secret()
    if not secret:
        return url
    return f"{CDN_BASE_URL}/?{urlencode({'url': url, 'sig': sign_url(url), **params})}"


def metadata_song_thumbnail_url(url: str | None) -> str | None:
    """A song thumbnail as /stations-metadata and its history serve it.

    Streaming pods copy this URL into the HLS playlist, so the song a client
    learns from the playlist must name the very image the API names.
    """
    return proxy_image_url(url, width=250, format="webp")
