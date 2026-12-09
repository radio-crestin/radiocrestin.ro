"""Answering by email: a forward address replies to a forwarded email, and the answer goes out in the
mailbox's name, to the sender, in the sender's conversation.

Only a reply from an address the email was forwarded to, that quotes the Message-ID of that forward, is sent
on. The Message-ID is random and only in the forward, so a From header alone (which anyone can write) is not
enough. Only the text above the quote is sent, with the files attached to the reply.
"""
import re

from ..models import Direction, Email, Kind
from . import attachments, compose, outbox, safe_html, threads

QUOTE_START = re.compile(
    r'^\s*(>|(On|Pe|În) .+ (wrote|a scris):\s*$|-{2,}\s*(Original Message|Forwarded message|Mesaj original)'
    r'|(From|De la):\s)',
    re.IGNORECASE,
)


def original_for(mailbox, message) -> Email | None:
    """The received email whose forward this message answers, if it comes from an address it was forwarded to."""
    sender = message.from_email.lower()
    if sender not in {address.lower() for address in mailbox.forward_addresses()}:
        return None
    for message_id in threads.id_forms([message.in_reply_to, *message.references]):
        original = (Email.objects.filter(mailbox=mailbox, direction=Direction.INCOMING,
                                         metadata__forward_message_ids__contains=[message_id])
                    .select_related('mailbox', 'thread').first())
        if original and sender in {address.lower() for address in original.metadata.get('forwarded_to', [])}:
            return original
    return None


def without_quote(text: str) -> str:
    """The text above the quoted message (for providers that don't separate it)."""
    kept = []
    for line in (text or '').splitlines():
        if QUOTE_START.match(line):
            break
        kept.append(line)
    return '\n'.join(kept).strip()


def answer(original: Email, received: Email, reply_text: str = '') -> Email | None:
    """The reply to the sender, queued in the mailbox's name; None when the email added nothing to send."""
    text = (reply_text or without_quote(received.body_text or safe_html.to_text(received.body_html))).strip()
    files = [item for item in received.attachments.all() if not item.is_inline]  # not signature pictures
    if not text and not files:
        return None
    values = compose.reply(original)
    reply = outbox.create(
        original.mailbox, to=values.to, subject=values.subject, text=text, html=safe_html.text_to_html(text),
        parent=original, kind=Kind.REPLY, metadata={'sent_by_email_from': received.from_email},
    )
    for item in files:
        attachments.copy(item, reply)
    return reply
