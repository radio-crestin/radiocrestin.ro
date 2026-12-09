"""Forwarding each received email to the mailbox's forward addresses (Mailbox.forward_to)."""
from django.utils.html import escape

from .. import connectors
from ..connectors import telnyx
from ..models import Email, Kind
from . import attachments, mailboxes, outbox


def forward_received(email_obj: Email) -> list[str]:
    """Forwards it once; the addresses it went to. Mail from our own mailboxes isn't forwarded (no loops)."""
    to = email_obj.mailbox.forward_addresses()
    # Not our own mail, nor mail from where we forward (no loops with an out-of-office reply), nor automatic mail.
    sender = email_obj.from_email.lower()
    if (not to or email_obj.metadata.get('forwarded_to') or email_obj.metadata.get('automatic')
            or sender in mailboxes.own_addresses() or sender in {address.lower() for address in to}):
        return []
    note = forward_note(email_obj)
    if connectors.can_forward_as_received(email_obj):
        message_id = telnyx.forward(email_obj, to, note)
    else:
        copy = outbox.create(
            email_obj.mailbox, to=to, subject=f'Fwd: {email_obj.subject}',
            text=f'{note}\n\n{forwarded_text(email_obj)}', kind=Kind.FORWARD, parent=email_obj, thread=email_obj.thread,
        )
        for attachment in email_obj.attachments.all():
            attachments.copy(attachment, copy)
        message_id = outbox.deliver(copy).message_id
    # A reply to the forward that quotes this Message-ID is sent on to the sender (services/relay.py).
    email_obj.metadata = {**email_obj.metadata, 'forwarded_to': to, 'forward_message_ids': [message_id]}
    email_obj.save(update_fields=['metadata', 'updated_at'])
    return to


def forward_note(email_obj: Email) -> str:
    """Tells whoever gets the forward that replying answers the sender in the mailbox's name."""
    box = email_obj.mailbox
    name = box.name or box.email
    sender = ', '.join(email_obj.reply_to_emails or [email_obj.from_email])
    return (f'{name} received this email at {box.email}. Reply to it to answer {sender}: your reply is sent '
            f'from {name} <{box.email}>, not from your own address, and is kept with the conversation in the inbox. '
            'Only what you write above the quoted message is sent, with the files you attach.')


def header_lines(email_obj: Email) -> list[str]:
    sender = f'{email_obj.from_name} <{email_obj.from_email}>' if email_obj.from_name else email_obj.from_email
    when = email_obj.received_at or email_obj.sent_at or email_obj.created_at
    lines = [f'From: {sender}', f'Date: {when:%Y-%m-%d %H:%M}', f'Subject: {email_obj.subject}',
             f'To: {", ".join(email_obj.to_emails)}']
    if email_obj.cc_emails:
        lines.append(f'Cc: {", ".join(email_obj.cc_emails)}')
    return lines


def forwarded_text(email_obj: Email) -> str:
    from .safe_html import to_text
    body = email_obj.body_text or to_text(email_obj.body_html)
    return '\n'.join(['---------- Forwarded message ----------', *header_lines(email_obj), '', body])


def forwarded_html(email_obj: Email) -> str:
    """The forwarded message under an empty first line for the note, as escaped text."""
    from .safe_html import text_to_html, to_text
    body = email_obj.body_text or to_text(email_obj.body_html)
    header = '<br>'.join(escape(line) for line in ['---------- Forwarded message ----------', *header_lines(email_obj)])
    return f'<p><br></p><p>{header}</p>{text_to_html(body)}'
