"""Every 10 minutes: lyrics from LRCLIB for the songs played lately that have none (services/lrclib.py)."""
import logging

from celery import shared_task

from ..services import lrclib

logger = logging.getLogger(__name__)

# About 70 s a run, 21,600 songs a day: past the ~12,000 the stations play in a day, so a backlog
# (a new station, many new songs) clears within hours. One request at a time, ~100 a minute: far
# under what LRCLIB allows our registered application (services/lrclib.py).
SONGS_PER_RUN = 150


@shared_task(ignore_result=True)
def fill_in_song_lyrics():
    counts = lrclib.fill_in(SONGS_PER_RUN)
    logger.info('LRCLIB lyrics: %(checked)s songs looked up, %(found)s found, unreachable: %(unreachable)s',
                counts)
    return counts
