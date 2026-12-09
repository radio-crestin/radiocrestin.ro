"""Sends through the mailbox's own SMTP server (any provider: Resend, SES, Gmail…)."""
from django.core.mail.backends.smtp import EmailBackend as SmtpBackend

from ..models import Connection
from ..services import mime
from .base import ConnectorError, SendResult


def send(email_obj) -> SendResult:
    mailbox = email_obj.mailbox
    if not mailbox.smtp_server:
        raise ConnectorError(f'{mailbox.email} has no SMTP server')
    connection = SmtpBackend(
        host=mailbox.smtp_server, port=mailbox.smtp_port,
        username=mailbox.smtp_username, password=mailbox.smtp_password,
        use_ssl=mailbox.smtp_connection_type == Connection.SSL,
        use_tls=mailbox.smtp_connection_type == Connection.TLS,
        timeout=30, fail_silently=False,
    )
    message = mime.build(email_obj)
    message.connection = connection
    message.send()
    return SendResult(message_id=email_obj.message_id)
