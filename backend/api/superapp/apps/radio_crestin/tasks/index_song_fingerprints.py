"""Every minute: new and changed recording fingerprints join the index that finds songs by their sound
(services/fingerprint_index.py)."""
import logging

from celery import shared_task
from django.core.cache import cache

from ..services import fingerprint_index

logger = logging.getLogger(__name__)

# One run at a time, for at most SECONDS: rebuilding an emptied index of 20,000 recordings takes ~6
# minutes (services/fingerprint_index.py), over the next runs.
LOCK = 'index-song-fingerprints'
SECONDS = 4 * 60
LOCK_SECONDS = 10 * 60


@shared_task(ignore_result=True)
def index_song_fingerprints():
    if not cache.add(LOCK, True, LOCK_SECONDS):
        return 0
    try:
        indexed = fingerprint_index.upsert(seconds=SECONDS)
    finally:
        cache.delete(LOCK)
    if indexed:
        logger.info('Song fingerprint index: %s recordings added', indexed)
    return indexed
