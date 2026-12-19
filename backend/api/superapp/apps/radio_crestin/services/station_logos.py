"""A station's logo is a file of our public bucket (`Stations.thumbnail`), and its
`thumbnail_url`, which the apps and the website load, names that file only once it is there.

Logos uploaded before the move to our bucket can still be only in the older one. Saving such a
station used to point its URL at a file our bucket never had: RVE Sibiu and Radio Ekklesia lost
their logos that way in December 2026. `restore_missing_logos` (every hour) copies such a file in,
from the URL the station still shows or from an older bucket, and then points the URL at it.
"""
import logging
from dataclasses import dataclass, field
from io import BytesIO

from django.core.files.base import ContentFile
from PIL import Image

from ..models import Stations
from ..tasks.copy_thumbnail import _download
from . import web_deploy

logger = logging.getLogger(__name__)

# Public buckets where logos were uploaded before ours, read by the file's name.
OLDER_BUCKETS = ('https://fsn1.your-objectstorage.com/prod-rke2-radiocrestin-admin-storage/public/',)


@dataclass
class Restored:
    copied: list = field(default_factory=list)  # slugs whose file was copied into our bucket
    repointed: list = field(default_factory=list)  # slugs whose URL now names our file
    lost: list = field(default_factory=list)  # slugs whose file is in no bucket we can read


def logo_is_stored(station: Stations) -> bool:
    """True when the station's uploaded logo is a file of our bucket."""
    return bool(station.thumbnail) and station.thumbnail.storage.exists(station.thumbnail.name)


def restore_missing_logos() -> Restored:
    """Brings every station's missing logo into our bucket and points its URL at it."""
    restored = Restored()
    for station in Stations.objects.exclude(thumbnail='').exclude(thumbnail__isnull=True).order_by('pk'):
        if not logo_is_stored(station):
            if not _copy_into_our_bucket(station):
                restored.lost.append(station.slug)
                continue
            restored.copied.append(station.slug)
        if station.thumbnail_url != station.thumbnail.url:
            Stations.objects.filter(pk=station.pk).update(thumbnail_url=station.thumbnail.url)
            restored.repointed.append(station.slug)
    if restored.copied or restored.repointed:
        web_deploy.schedule()
    if restored.lost:
        logger.error("Station logos in no bucket: %s", ', '.join(restored.lost))
    return restored


def _copy_into_our_bucket(station: Stations) -> bool:
    name = station.thumbnail.name
    for url in _sources(station):
        content = _download(url).content
        if content and _is_picture(content):
            stored = station.thumbnail.storage.save(name, ContentFile(content))
            if stored != name:  # the storage chose another name
                Stations.objects.filter(pk=station.pk).update(thumbnail=stored)
                station.thumbnail.name = stored
            logger.warning("Station %s: logo %s copied into our bucket from %s", station.slug, stored, url)
            return True
    return False


def _sources(station: Stations) -> list[str]:
    """The URL the station shows (when it isn't ours), then the file's place in each older bucket."""
    ours = station.thumbnail.url
    shown = [station.thumbnail_url] if station.thumbnail_url and station.thumbnail_url != ours else []
    return shown + [f'{bucket}{station.thumbnail.name}' for bucket in OLDER_BUCKETS]


def _is_picture(content: bytes) -> bool:
    try:
        with Image.open(BytesIO(content)) as image:
            image.verify()
        return True
    except Exception:  # Pillow raises many kinds for what is no picture
        return False
