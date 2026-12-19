"""Forwarding each received email to the mailbox's forward addresses (Mailbox.forward_to)."""
from django.utils.html import escape

from .. import connectors
from ..models import Email
from . import mailboxes


def forward_received(email_obj: Email) -> list[str]:
    """Forwards it once; the addresses it went to. Mail from our own mailboxes isn't forwarded (no loops)."""
    to = email_obj.mailbox.forward_addresses()
    # Not our own mail, nor mail from where we forward (no loops with an out-of-office reply), nor automatic mail.
    sender = email_obj.from_email.lower()
    if (not to or email_obj.metadata.get('forwarded_to') or email_obj.metadata.get('automatic')
            or sender in mailboxes.own_addresses() or sender in {address.lower() for address in to}):
        return []
    note = reply_note(email_obj)
    message_id = connectors.send_copy(connectors.Copy(
        mailbox=email_obj.mailbox, to=to, subject=f'Fwd: {email_obj.subject}',
        text=f'{forwarded_text(email_obj)}\n\n{note}', html=f'{forwarded_block_html(email_obj)}<p>{escape(note)}</p>',
        attachments=list(email_obj.attachments.all()), key=f'forward-{email_obj.pk}',
    ))
    # A reply to the forward that quotes this Message-ID is sent on to the sender (services/relay.py).
    email_obj.metadata = {**email_obj.metadata, 'forwarded_to': to, 'forward_message_ids': [message_id]}
    email_obj.save(update_fields=['metadata', 'updated_at'])
    return to


def reply_note(email_obj: Email) -> str:
    """The line under a forward: where a reply to it goes, and in whose name."""
    box = email_obj.mailbox
    sender = ', '.join(email_obj.reply_to_emails or [email_obj.from_email])
    return f'Your reply to this email will be sent to {sender} from {box.name or box.email} <{box.email}>.'


def forwarded_block_html(email_obj: Email) -> str:
    """The forwarded message: its header lines, then its text, or its HTML cut to the inbox's safe tags."""
    from .safe_html import incoming, text_to_html
    header = '<br>'.join(escape(line) for line in ['---------- Forwarded message ----------', *header_lines(email_obj)])
    body = text_to_html(email_obj.body_text) if email_obj.body_text else incoming(email_obj.body_html)
    return f'<p>{header}</p>{body}'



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
