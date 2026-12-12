"""Background work: syncing mailboxes, forwarding received mail, retrying emails left queued.

Tasks take ids only (JSON), never email content.
"""
import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

logger = logging.getLogger(__name__)

STUCK_AFTER = timedelta(minutes=2)


@shared_task
def sync_mailbox(mailbox_id: str):
    from .models import Mailbox
    from .services import inbound
    mailbox = Mailbox.objects.filter(pk=mailbox_id, is_active=True).first()
    return {'new': inbound.sync(mailbox)} if mailbox else {'new': 0}


@shared_task
def sync_all_mailboxes():
    from .models import Mailbox, Receiving
    from .services import inbound
    new = {}
    for mailbox in Mailbox.objects.filter(is_active=True).exclude(receiving=Receiving.NONE):
        try:
            new[mailbox.email] = inbound.sync(mailbox)
        except Exception as error:
            logger.error('Syncing %s failed: %s', mailbox.email, error)
    return new


@shared_task(bind=True, max_retries=5, default_retry_delay=120)
def forward_email(self, email_id: str):
    from .models import Email
    from .services import forwarding
    email_obj = Email.objects.select_related('mailbox').filter(pk=email_id).first()
    if email_obj is None:
        return {'forwarded_to': []}
    try:
        return {'forwarded_to': forwarding.forward_received(email_obj)}
    except Exception as error:
        logger.warning('Forwarding %s failed: %s', email_id, error)
        raise self.retry(exc=error)


@shared_task
def send_email(email_id: str):
    """Sends one queued email, so the admin's Send doesn't wait for the provider; a failure stays on the email."""
    from .models import Email, Status
    from .services import outbox
    email_obj = Email.objects.select_related('mailbox', 'thread').filter(pk=email_id, status=Status.QUEUED).first()
    if email_obj is None:
        return {'sent': False}
    try:
        outbox.deliver(email_obj)
    except Exception as error:
        logger.warning('Email %s not sent: %s', email_id, error)
        return {'sent': False}
    return {'sent': True}


@shared_task
def deliver_queued():
    """Sends emails still queued a while after they were created (a worker stopped mid-send)."""
    from .models import Email, Status
    from .services import outbox
    stuck = Email.objects.filter(status=Status.QUEUED, updated_at__lt=timezone.now() - STUCK_AFTER)
    delivered = 0
    for email_obj in stuck.select_related('mailbox')[:100]:
        try:
            outbox.deliver(email_obj)
            delivered += 1
        except Exception as error:
            logger.error('Queued email %s not sent: %s', email_obj.pk, error)
    return {'delivered': delivered}
