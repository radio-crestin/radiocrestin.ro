"""Each contact message also opens a conversation in the inbox, from its sender, so the team replies there."""
import logging

from superapp.apps.email.services import inbound, mailboxes

from ..models import ContactMessage
from . import contact_notify

logger = logging.getLogger(__name__)


def _images(message: ContactMessage):
    for image in message.images.all():
        with image.image.open('rb') as handle:
            yield image.image.name.rsplit('/', 1)[-1], handle.read(), ''


def record(message: ContactMessage) -> bool:
    """Opens the conversation once; False when there is no mailbox to put it in."""
    if message.email_thread_id:
        return True
    mailbox = mailboxes.for_sender('')
    if mailbox is None:
        return False
    subject = f'{message.get_kind_display()}: {message.subject or message.email}'
    email_obj = inbound.record(
        mailbox, from_email=message.email, from_name=message.name, subject=subject,
        text=contact_notify.summary(message), files=list(_images(message)),
        metadata={'contact_message_id': message.pk},
    )
    ContactMessage.objects.filter(pk=message.pk).update(email_thread=email_obj.thread)
    return True
