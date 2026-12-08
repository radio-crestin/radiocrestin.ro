"""Every 10 minutes: the songs played this week join the lyrics worker's queue (services/song_recordings.py)."""
import logging

from celery import shared_task

from ..services import song_recordings

logger = logging.getLogger(__name__)


@shared_task(ignore_result=True)
def queue_song_recordings():
    queued = song_recordings.enqueue()
    if queued:
        logger.info('Lyrics worker queue: %s songs added', queued)
    return queued
