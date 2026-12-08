"""Every night at 01:00 Romanian time: versete-biblice.ro's verses of the day, today and the next 7 days.

The beat reads its crontabs in UTC (DJANGO_CELERY_BEAT_TZ_AWARE is off: a crontab's own time zone is
ignored), and 01:00 in Romania is 23:00 UTC in winter and 22:00 UTC in summer. So the beat calls this at
both (`settings.py`, with `nightly=True`) and only the call that falls at 01:00 in Romania fetches.
"""
import logging

import requests
from celery import shared_task
from django.utils import timezone

from ..services import daily_verse_sync
from ..services.daily_verse import ROMANIA, day_in_romania

logger = logging.getLogger(__name__)

NIGHTLY_HOUR = 1
# While the site is down: tries again 5, 15, 30 and 60 minutes later; the days fetched before stay.
RETRY_DELAYS_SECONDS = (5 * 60, 15 * 60, 30 * 60, 60 * 60)


def is_nightly_hour(now) -> bool:
    return now.astimezone(ROMANIA).hour == NIGHTLY_HOUR


@shared_task(bind=True, queue='priority', max_retries=len(RETRY_DELAYS_SECONDS))
def sync_daily_verses(self, nightly=False):
    now = timezone.now()
    if nightly and not is_nightly_hour(now):
        return {'skipped': f'{now.astimezone(ROMANIA):%H:%M} in Romania is not the nightly hour'}
    today = day_in_romania(now)
    try:
        verses = daily_verse_sync.sync(today)
    except requests.RequestException as error:
        logger.warning('versete-biblice.ro unreachable (try %s): %s', self.request.retries + 1, error)
        delay = RETRY_DELAYS_SECONDS[min(self.request.retries, len(RETRY_DELAYS_SECONDS) - 1)]
        # A retry runs whatever the hour.
        raise self.retry(exc=error, countdown=delay, kwargs={})
    days = [verse.date for verse in verses]
    if today not in days:
        logger.warning('versete-biblice.ro has no verse of the day for %s; the apps get the fallback', today)
    logger.info('Synced %s daily verses from versete-biblice.ro', len(verses))
    return {'success': True, 'today_found': today in days, 'synced': [f'{v.date} {v.reference}' for v in verses]}
