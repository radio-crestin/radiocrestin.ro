"""Fills the stations' listening days from the now-playing history (services/listening_days.py): hourly, behind
SETUP_SCHEDULED_TASKS; the first run fills every day the history still holds."""
import logging

from celery import shared_task

from ..services import listening_days

logger = logging.getLogger(__name__)


@shared_task(ignore_result=True, soft_time_limit=25 * 60, time_limit=30 * 60)
def update_listening_days():
    days = listening_days.fill()
    if days:
        logger.info('Listening days filled: %s', ', '.join(f'{day:%Y-%m-%d}' for day in days))
    return [f'{day:%Y-%m-%d}' for day in days]
