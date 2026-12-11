"""The reviews' emails, off the request (services/reviews.py decides who gets what): the reviewer's copy of the
station's reply, and the owner's email about a new written review."""
import logging

from celery import shared_task

from ..services import reviews

logger = logging.getLogger(__name__)


@shared_task(soft_time_limit=60, time_limit=60)
def send_reply_email(review_id: int):
    """The reply to the reviewer, queued 10 minutes after it was written or edited (services/reviews.py)."""
    try:
        outcome = reviews.email_reply(review_id)
    except Exception as error:
        logger.error('Reply email for review %s failed: %s', review_id, error)
        return {'success': False, 'message': str(error)}
    return {'success': outcome == 'sent', 'message': outcome}


@shared_task(rate_limit='30/m', soft_time_limit=60, time_limit=60)
def send_new_review_email(review_id: int):
    try:
        outcome = reviews.notify_owner(review_id)
    except Exception as error:
        logger.error('New review email for review %s failed: %s', review_id, error)
        return {'success': False, 'message': str(error)}
    return {'success': outcome == 'sent', 'message': outcome}
