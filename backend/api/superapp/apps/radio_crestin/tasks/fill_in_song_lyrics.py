"""Every 10 minutes: lyrics from LRCLIB for the songs played lately that have none (services/lrclib.py)."""
import logging

from celery import shared_task

from ..services import lrclib

logger = logging.getLogger(__name__)

# About 15 s a run at LRCLIB's pace, 7,200 songs a day: well past the songs the stations play.
SONGS_PER_RUN = 50


@shared_task(ignore_result=True)
def fill_in_song_lyrics():
    counts = lrclib.fill_in(SONGS_PER_RUN)
    logger.info('LRCLIB lyrics: %(checked)s songs looked up, %(found)s found, unreachable: %(unreachable)s',
                counts)
    return counts
