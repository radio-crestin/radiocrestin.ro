"""Connectors: how each mailbox sends (Telnyx or SMTP) and receives (Telnyx or IMAP)."""
from .base import Candidate, ConnectorError, Copy, InboundAttachment, InboundMessage, SendResult


def send(email_obj) -> SendResult:
    from . import smtp, telnyx
    senders = {'telnyx': telnyx.send, 'smtp': smtp.send}
    return senders[email_obj.mailbox.sending](email_obj)


def fetch_new(mailbox):
    from . import imap, telnyx
    receivers = {'telnyx': telnyx.fetch_new, 'imap': imap.fetch_new}
    receiver = receivers.get(mailbox.receiving)
    return receiver(mailbox) if receiver else iter(())


def is_ready(mailbox) -> bool:
    """Whether the mailbox's sending connector is configured (a key, a server)."""
    from django.conf import settings
    if mailbox.sending == 'telnyx':
        return bool(getattr(settings, 'TELNYX_API_KEY', ''))
    return bool(mailbox.smtp_server)


def send_copy(copy: Copy) -> str:
    """Sends a message that is not kept; the Message-ID it went out with."""
    from . import smtp, telnyx
    senders = {'telnyx': telnyx.send_copy, 'smtp': smtp.send_copy}
    return senders[copy.mailbox.sending](copy)


__all__ = [
    'Candidate', 'ConnectorError', 'Copy', 'InboundAttachment', 'InboundMessage', 'SendResult',
    'fetch_new', 'is_ready', 'send', 'send_copy',
]
