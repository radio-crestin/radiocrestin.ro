"""Sends through the mailbox's own SMTP server (any provider: Resend, SES, Gmail…)."""
from email.utils import formataddr, make_msgid

from django.core.mail import EmailMultiAlternatives
from django.core.mail.backends.smtp import EmailBackend as SmtpBackend

from ..models import Connection
from ..services import mime
from .base import ConnectorError, SendResult


def _connection(mailbox) -> SmtpBackend:
    if not mailbox.smtp_server:
        raise ConnectorError(f'{mailbox.email} has no SMTP server')
    return SmtpBackend(
        host=mailbox.smtp_server, port=mailbox.smtp_port,
        username=mailbox.smtp_username, password=mailbox.smtp_password,
        use_ssl=mailbox.smtp_connection_type == Connection.SSL,
        use_tls=mailbox.smtp_connection_type == Connection.TLS,
        timeout=30, fail_silently=False,
    )


def send(email_obj) -> SendResult:
    message = mime.build(email_obj)
    message.connection = _connection(email_obj.mailbox)
    message.send()
    return SendResult(message_id=email_obj.message_id)


def send_copy(copy) -> str:
    """A message that is not kept (a forward); the Message-ID it went out with."""
    mailbox = copy.mailbox
    message_id = make_msgid(domain=mailbox.domain)
    message = EmailMultiAlternatives(
        copy.subject, copy.text, formataddr((mailbox.name, mailbox.email)), copy.to,
        headers={'Message-ID': message_id}, connection=_connection(mailbox),
    )
    message.attach_alternative(copy.html, 'text/html')
    for attachment in copy.attachments:
        with attachment.file.open('rb') as handle:
            message.attach(attachment.filename, handle.read(), attachment.content_type or None)
    message.send()
    return message_id
