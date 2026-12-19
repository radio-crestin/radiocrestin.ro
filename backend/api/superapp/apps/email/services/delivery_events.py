"""Telnyx's delivery webhooks (one per recipient): the status of each recipient of a sent email."""
from django.db import transaction
from django.utils import timezone

from ..models import Direction, Email, Status

EVENT_STATUS = {
    'email.sent': 'sent',
    'email.deferred': 'deferred',
    'email.delivered': 'delivered',
    'email.bounced': 'bounced',
    'email.failed': 'failed',
    'email.complained': 'complained',
}
# Events arrive out of order: a recipient's status only moves forward (a bounce can follow a delivery).
RANK = {'sent': 1, 'deferred': 2, 'delivered': 3, 'bounced': 4, 'failed': 4, 'complained': 4}
NOT_DELIVERED = {'bounced', 'failed', 'complained'}


def _recipient(payload: dict) -> str:
    for kind in ('to', 'cc', 'bcc'):
        value = payload.get(kind)
        if isinstance(value, dict) and value.get('email'):
            return str(value['email']).lower()
    return '*'


def overall_status(email_obj: Email) -> str:
    statuses = [item.get('status') for item in email_obj.delivery.values()]
    if NOT_DELIVERED & set(statuses):
        return Status.BOUNCED
    if statuses.count('delivered') >= len(email_obj.recipients):
        return Status.DELIVERED
    return Status.SENT


def record(event: dict) -> bool:
    """Applies one webhook event; False when it isn't about an email sent from here."""
    payload = event.get('payload') or {}
    status = EVENT_STATUS.get(event.get('event_type'))
    if not status or not payload.get('id'):
        return False
    with transaction.atomic():
        email_obj = (Email.objects.select_for_update()
                     .filter(provider_id=str(payload['id'])[:64], direction=Direction.OUTGOING).first())
        if email_obj is None:
            return False
        recipient = _recipient(payload)
        current = email_obj.delivery.get(recipient) or {}
        if RANK[status] >= RANK.get(current.get('status'), 0):
            entry = {'status': status, 'at': str(event.get('occurred_at') or payload.get('occurred_at') or '')}
            error = (payload.get('error_evidence') or {}).get('message')
            if error:
                entry['error'] = str(error)[:500]
            email_obj.delivery = {**email_obj.delivery, recipient: entry}
        email_obj.status = overall_status(email_obj)
        if email_obj.status == Status.DELIVERED and not email_obj.delivered_at:
            email_obj.delivered_at = timezone.now()
        email_obj.save(update_fields=['delivery', 'status', 'delivered_at', 'updated_at'])
    return True
