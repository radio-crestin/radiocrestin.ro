"""Every 5 minutes: songs made before variants are put right and merged into the song their spelling
names, a batch at a time, so duplicates go away over time (services/song_variants.py `upsert`)."""
import logging

from celery import shared_task
from django.core.cache import cache

from ..services import song_variants

logger = logging.getLogger(__name__)

LOCK = 'dedupe-songs'
LOCK_SECONDS = 15 * 60


@shared_task(ignore_result=True)
def dedupe_songs():
    if not cache.add(LOCK, True, LOCK_SECONDS):
        return 0
    try:
        seen = song_variants.upsert()
    finally:
        cache.delete(LOCK)
    if seen:
        logger.info('Songs put right and merged: %s seen', seen)
    return seen
