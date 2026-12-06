"""Every morning at 7: the coming days' verses of the day from versete-biblice.ro."""
import logging

from celery import shared_task
from django.utils import timezone

from ..services import daily_verse_sync
from ..services.daily_verse import day_in_romania

logger = logging.getLogger(__name__)


@shared_task(queue='priority')
def sync_daily_verses():
    verses = daily_verse_sync.sync(day_in_romania(timezone.now()))
    logger.info('Synced %s daily verses from versete-biblice.ro', len(verses))
    return {'success': True, 'synced': [f'{v.date} {v.reference}' for v in verses]}
