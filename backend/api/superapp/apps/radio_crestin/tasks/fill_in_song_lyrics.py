"""Lyrics from LRCLIB for the songs that have none (services/lrclib.py): the ones played lately
first, then the catalogue's backlog, for up to `RUN_SECONDS`. No longer scheduled (2026-12-12):
LRCLIB's lyrics are never shown (services/song_lyrics_versions.py)."""
import logging

from celery import shared_task
from django.core.cache import cache

from ..services import lrclib

logger = logging.getLogger(__name__)

# Most of the 10 minutes between runs: ~5,000 songs a run at LRCLIB's pace (services/lrclib.py),
# so the ~220,000 songs never looked up clear in a few hours. Once they have, a run looks up the
# day's new songs in seconds.
RUN_SECONDS = 8 * 60
# One run at a time: a late queue must not start a second one over the same songs.
LOCK_KEY = 'radio_crestin:fill_in_song_lyrics'


@shared_task(ignore_result=True, time_limit=RUN_SECONDS + 120, soft_time_limit=RUN_SECONDS + 120)
def fill_in_song_lyrics():
    if not cache.add(LOCK_KEY, 1, RUN_SECONDS + 120):
        logger.info('LRCLIB lyrics: the previous run is still going')
        return None
    try:
        counts = lrclib.fill_in_for(RUN_SECONDS)
    finally:
        cache.delete(LOCK_KEY)
    logger.info('LRCLIB lyrics: %(checked)s songs looked up, %(found)s found, unreachable: %(unreachable)s',
                counts)
    return counts
