"""Every night at 01:00 Romanian time: the WhatsApp groups' verse of the day, from resursecrestine.ro.

The beat reads its crontabs in UTC (DJANGO_CELERY_BEAT_TZ_AWARE is off: a crontab's own time zone is
ignored), and 01:00 in Romania is 23:00 UTC in winter and 22:00 UTC in summer. So the beat calls this at
both (`settings.py`, with `nightly=True`) and only the call that falls at 01:00 in Romania fetches.
While the site is down, or its feed still shows yesterday's verse, it tries again every 20 minutes
until 07:00, before the WhatsApp groups get the verse at 08:30.
"""
import logging

import requests
from celery import shared_task
from django.utils import timezone

from ..services import daily_verse_sync
from ..services.daily_verse import ROMANIA, day_in_romania

logger = logging.getLogger(__name__)

NIGHTLY_HOUR = 1
RETRY_EVERY_SECONDS = 20 * 60
MAX_RETRIES = 18  # 6 hours


class FeedNotUpdated(Exception):
    """The feed still shows an earlier day's verse."""


def is_nightly_hour(now) -> bool:
    return now.astimezone(ROMANIA).hour == NIGHTLY_HOUR


@shared_task(bind=True, queue='priority', max_retries=MAX_RETRIES, default_retry_delay=RETRY_EVERY_SECONDS)
def sync_daily_verses(self, nightly=False):
    now = timezone.now()
    if nightly and not is_nightly_hour(now):
        return {'skipped': f'{now.astimezone(ROMANIA):%H:%M} in Romania is not the nightly hour'}
    today = day_in_romania(now)
    try:
        verse = daily_verse_sync.sync(today)
    except (requests.RequestException, daily_verse_sync.SiteAnswerError) as error:
        logger.warning('resursecrestine.ro verse of the day unavailable (try %s): %s', self.request.retries + 1, error)
        # A retry runs whatever the hour.
        raise self.retry(exc=error, kwargs={})
    if verse.date < today:
        logger.info('The feed still shows the verse of %s; trying again in 20 minutes', verse.date)
        raise self.retry(exc=FeedNotUpdated(f'The feed still shows the verse of {verse.date}'), kwargs={})
    logger.info('Verse of the day for %s: %s', verse.date, verse.reference)
    return {'success': True, 'synced': f'{verse.date} {verse.reference}'}
