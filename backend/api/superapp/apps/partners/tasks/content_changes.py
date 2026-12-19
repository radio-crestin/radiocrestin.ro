"""The emails of articles and announcements waiting for approval, off the request (services/content_changes.py
decides who gets what): the team's notice of a version waiting, and staff's decision to the owner."""
import logging

from celery import shared_task

from ..services import content_changes

logger = logging.getLogger(__name__)


@shared_task(rate_limit='30/m', soft_time_limit=60, time_limit=60)
def send_team_email(change_id: int):
    """Queued TEAM_EMAIL_DELAY after the version was sent: a newer one sent meanwhile replaced it (one email)."""
    try:
        outcome = content_changes.email_team(change_id)
    except Exception as error:
        logger.error('Team email for content change %s failed: %s', change_id, error)
        return {'success': False, 'message': str(error)}
    return {'success': outcome == 'sent', 'message': outcome}


@shared_task(rate_limit='30/m', soft_time_limit=60, time_limit=60)
def send_decision_email(change_id: int):
    try:
        outcome = content_changes.email_decision(change_id)
    except Exception as error:
        logger.error('Decision email for content change %s failed: %s', change_id, error)
        return {'success': False, 'message': str(error)}
    return {'success': outcome == 'sent', 'message': outcome}
