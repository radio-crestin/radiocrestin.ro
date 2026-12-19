"""The partner's email when staff apply its changes (services/changes_live.py), off the request."""
import logging

from celery import shared_task

from ..services import changes_live

logger = logging.getLogger(__name__)


@shared_task(rate_limit='30/m', soft_time_limit=60, time_limit=60)
def send_changes_live_email(agreement_id: int, changes: list):
    try:
        outcome = changes_live.email(agreement_id, changes)
    except Exception as error:
        logger.error('Changes-live email for agreement %s failed: %s', agreement_id, error)
        return {'success': False, 'message': str(error)}
    return {'success': outcome == 'sent', 'message': outcome}
