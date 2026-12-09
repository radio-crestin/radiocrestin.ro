"""Raw MIME in and out: parsing a received message (IMAP) and building one to send (SMTP).

Parsing reads headers and decodes parts with the standard library only; no part is ever opened as
anything but bytes or text.
"""
import email
import email.policy
import email.utils
from email.message import EmailMessage as MimeMessage

from django.core.mail import EmailMultiAlternatives

from ..connectors.base import MAX_BODY_CHARS, InboundAttachment, InboundMessage, is_automatic, within_limits

MAX_RAW_BYTES = 50 * 1024 * 1024


def addresses(*values: str) -> list[str]:
    return [address for _name, address in email.utils.getaddresses([v for v in values if v]) if '@' in address]


def _text(part) -> str:
    try:
        return part.get_content()
    except (LookupError, UnicodeError, AssertionError):
        payload = part.get_payload(decode=True) or b''
        return payload.decode('utf-8', 'replace')


def _attachments(message: MimeMessage, bodies) -> list[InboundAttachment]:
    found = []
    for part in message.walk():
        if part.is_multipart() or any(part is body for body in bodies):
            continue
        content_id = (part.get('Content-ID') or '').strip('<> ')
        filename = part.get_filename() or ''
        if not filename and not content_id and part.get_content_disposition() != 'attachment':
            continue
        found.append(InboundAttachment(
            filename=(filename or 'attachment')[:255],
            content_type=part.get_content_type(),
            content=part.get_payload(decode=True) or b'',
            content_id=content_id,
            is_inline=part.get_content_disposition() == 'inline',
        ))
    return found


def parse(raw: bytes) -> InboundMessage:
    if len(raw) > MAX_RAW_BYTES:
        raise ValueError('message too large')
    message = email.message_from_bytes(raw, policy=email.policy.default)
    text_part = message.get_body(preferencelist=('plain',))
    html_part = message.get_body(preferencelist=('html',))
    name, sender = email.utils.parseaddr(str(message.get('From', '')))
    attachments, skipped = within_limits(_attachments(message, [text_part, html_part]))
    date = message.get('Date')
    return InboundMessage(
        from_email=sender,
        from_name=name,
        to=addresses(str(message.get('To', ''))),
        cc=addresses(str(message.get('Cc', ''))),
        reply_to=addresses(str(message.get('Reply-To', ''))),
        subject=str(message.get('Subject', ''))[:255],
        text=_text(text_part)[:MAX_BODY_CHARS] if text_part else '',
        html=_text(html_part)[:MAX_BODY_CHARS] if html_part else '',
        message_id=str(message.get('Message-ID', '')).strip(),
        in_reply_to=str(message.get('In-Reply-To', '')).strip(),
        references=str(message.get('References', '')).split(),
        received_at=email.utils.parsedate_to_datetime(str(date)) if date else None,
        attachments=attachments,
        skipped_attachments=skipped,
        is_automatic=is_automatic(message.items()),
    )


def sender(email_obj) -> str:
    return email.utils.formataddr((email_obj.from_name, email_obj.from_email))


def build(email_obj) -> EmailMultiAlternatives:
    """The Django message of a stored outgoing email, with its threading headers and attachments."""
    headers = {'Message-ID': email_obj.message_id}
    if email_obj.in_reply_to:
        headers['In-Reply-To'] = email_obj.in_reply_to
    if email_obj.references:
        headers['References'] = email_obj.references
    message = EmailMultiAlternatives(
        subject=email_obj.subject, body=email_obj.body_text, from_email=sender(email_obj),
        to=email_obj.to_emails, cc=email_obj.cc_emails, bcc=email_obj.bcc_emails,
        reply_to=email_obj.reply_to_emails, headers=headers,
    )
    if email_obj.body_html:
        message.attach_alternative(email_obj.body_html, 'text/html')
    for attachment in email_obj.attachments.all():
        with attachment.file.open('rb') as handle:
            message.attach(attachment.filename, handle.read(), attachment.content_type or 'application/octet-stream')
    return message
