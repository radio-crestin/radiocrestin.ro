"""Each hour: how many songs each word the lyrics worker's AI uses describes (services/song_terms.py)."""
import logging

from celery import shared_task
from django.core.cache import cache

from ..services import song_terms

logger = logging.getLogger(__name__)

LOCK = 'count-song-terms'
LOCK_SECONDS = 30 * 60


@shared_task(ignore_result=True)
def count_song_terms():
    if not cache.add(LOCK, True, LOCK_SECONDS):
        return 0
    try:
        terms = song_terms.upsert()
    finally:
        cache.delete(LOCK)
    logger.info('Song terms counted: %s', terms)
    return terms
