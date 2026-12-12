"""EMAIL_BACKEND for the whole platform: every email Django sends is stored in its mailbox, then sent.

`send_mail()` and `EmailMessage(...).send()` anywhere go out through the sender's mailbox (by its address,
else the default mailbox) and its connector, and show in that mailbox's Sent folder. Two headers steer it
and are never sent:

- `X-Email-Private: 1` for sign-in codes and links: the content is never shown and is deleted once sent.
- `X-Email-Thread: <conversation id>` puts the email in an existing conversation.

With DEBUG on, mail no mailbox can send (none yet, or its connector has no key or server, as on a laptop) goes
to SUPERAPP_EMAIL_FALLBACK_BACKEND, the console by default. In production it raises instead: a sign-in code
must never end up in a log.
"""
import logging
import uuid
from email.mime.base import MIMEBase
from email.utils import parseaddr

from django.conf import settings
from django.core.mail import get_connection
from django.core.mail.backends.base import BaseEmailBackend

from . import connectors
from .models import Mailbox, Thread
from .services import attachments, mailboxes, mime, outbox, safe_html

logger = logging.getLogger(__name__)

PRIVATE_HEADER = 'X-Email-Private'
THREAD_HEADER = 'X-Email-Thread'
DEFAULT_FALLBACK = 'django.core.mail.backends.console.EmailBackend'


def _bodies(message) -> tuple[str, str]:
    text, html = '', ''
    if getattr(message, 'content_subtype', 'plain') == 'html':
        html = message.body
    else:
        text = message.body
    for content, mimetype in getattr(message, 'alternatives', []):
        if mimetype == 'text/html' and not html:
            html = content
    return text or safe_html.to_text(html), html


def _files(message):
    for item in message.attachments:
        if isinstance(item, MIMEBase):
            yield item.get_filename() or 'attachment', item.get_payload(decode=True) or b'', item.get_content_type()
        else:
            filename, content, mimetype = item
            yield filename or 'attachment', content.encode() if isinstance(content, str) else content, mimetype or ''


def _thread(value: str, mailbox: Mailbox):
    try:
        return Thread.objects.filter(pk=uuid.UUID(value), mailbox=mailbox).first()
    except ValueError:
        return None


def store(message, mailbox: Mailbox):
    """The outgoing Email of a Django EmailMessage, queued, with its files."""
    headers = dict(message.extra_headers)
    is_private = str(headers.pop(PRIVATE_HEADER, '')).strip() not in ('', '0', 'false')
    thread = _thread(str(headers.pop(THREAD_HEADER, '')), mailbox)
    name, _address = parseaddr(message.from_email or '')
    text, html = _bodies(message)
    email_obj = outbox.create(
        mailbox, to=mime.addresses(*message.to), cc=mime.addresses(*message.cc), bcc=mime.addresses(*message.bcc),
        reply_to=mime.addresses(*message.reply_to),
        subject=message.subject, text=text, html=html, headers=headers, thread=thread, is_private=is_private,
        from_name=name or mailbox.name,
    )
    for filename, content, mimetype in _files(message):
        attachments.save(email_obj, filename=filename, content=content, content_type=mimetype)
    return email_obj


class NoMailboxCanSend(Exception):
    """No active mailbox matches the sender, or its connector has no key or server."""


class EmailBackend(BaseEmailBackend):
    def _fallback(self, message) -> int:
        if not settings.DEBUG:
            raise NoMailboxCanSend(f'No mailbox can send {message.subject!r}: check the mailboxes and TELNYX_API_KEY')
        for header in (PRIVATE_HEADER, THREAD_HEADER):
            message.extra_headers.pop(header, None)
        logger.warning('No mailbox can send %r: it goes to the fallback backend (DEBUG)', message.subject)
        backend = getattr(settings, 'SUPERAPP_EMAIL_FALLBACK_BACKEND', DEFAULT_FALLBACK)
        return get_connection(backend, fail_silently=self.fail_silently).send_messages([message])

    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages:
            mailbox = mailboxes.for_sender(message.from_email)
            try:
                if mailbox is None or not connectors.is_ready(mailbox):
                    sent += self._fallback(message)
                    continue
                outbox.deliver(store(message, mailbox))
                sent += 1
            except Exception:
                if not self.fail_silently:
                    raise
                logger.exception('Email %r not sent', message.subject)
        return sent
