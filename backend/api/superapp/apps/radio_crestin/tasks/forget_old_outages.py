"""Deletes the outages that ended more than a year ago (services/uptime.py LOG_KEPT): daily, behind
SETUP_SCHEDULED_TASKS."""
import logging

from celery import shared_task

from ..services import uptime

logger = logging.getLogger(__name__)


@shared_task(ignore_result=True, soft_time_limit=5 * 60, time_limit=10 * 60)
def forget_old_outages():
    deleted = uptime.forget_old()
    if deleted:
        logger.info('Outages older than a year deleted: %s', deleted)
    return deleted
