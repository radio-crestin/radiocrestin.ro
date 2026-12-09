"""A new contact message: a conversation in the inbox (services/contact_inbox), and an email to the team
(services/contact_notify). One failing doesn't stop the other."""
import logging

from celery import shared_task

from ..models import ContactMessage
from ..services import contact_inbox, contact_notify

logger = logging.getLogger(__name__)


@shared_task
def notify_contact_message(message_id: int):
    message = ContactMessage.objects.filter(pk=message_id).first()
    if message is None:
        return {'success': False, 'message': 'not found'}
    try:
        in_inbox = contact_inbox.record(message)
    except Exception as error:
        logger.error('Contact message %s not added to the inbox: %s', message_id, error)
        in_inbox = False
    try:
        sent = contact_notify.send(message)
    except Exception as error:
        logger.error('Contact notification for %s failed: %s', message_id, error)
        return {'success': False, 'in_inbox': in_inbox, 'message': str(error)}
    if not sent:
        logger.info('Contact notification skipped: %s is not set', contact_notify.RECIPIENTS_ENV)
    return {'success': sent, 'in_inbox': in_inbox}
