from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

# Limits on what an incoming email may bring in; anything above is left out, not stored.
MAX_BODY_CHARS = 1_000_000
MAX_ATTACHMENT_BYTES = 25 * 1024 * 1024
MAX_ATTACHMENTS_BYTES = 40 * 1024 * 1024
MAX_ATTACHMENTS = 30


class ConnectorError(Exception):
    """A provider refused or failed a request; the message says which and why."""


@dataclass
class InboundAttachment:
    filename: str
    content_type: str
    content: bytes
    content_id: str = ''
    is_inline: bool = False


@dataclass
class InboundMessage:
    """An email as a connector received it, before it is stored."""

    from_email: str
    from_name: str = ''
    to: list[str] = field(default_factory=list)
    cc: list[str] = field(default_factory=list)
    reply_to: list[str] = field(default_factory=list)
    subject: str = ''
    text: str = ''
    html: str = ''
    message_id: str = ''
    in_reply_to: str = ''
    references: list[str] = field(default_factory=list)
    provider_id: str = ''
    provider_thread_id: str = ''
    received_at: datetime | None = None
    attachments: list[InboundAttachment] = field(default_factory=list)
    skipped_attachments: list[str] = field(default_factory=list)
    is_spam: bool = False
    reply_text: str = ''  # the text above the quoted message, when the provider found a quote
    is_automatic: bool = False  # an auto-reply or bulk mail, not a person writing (is_automatic())
    provider_inbox_id: str = ''  # the provider's inbox it arrived in (Telnyx makes one per catch-all address)


@dataclass
class Candidate:
    """A message waiting at the provider: its id first, the content only when `load` is called."""

    provider_id: str
    load: Callable[[], InboundMessage]


@dataclass
class SendResult:
    provider_id: str = ''
    message_id: str = ''


@dataclass
class Copy:
    """A message sent straight from a mailbox and not kept (a forward): what send_copy takes."""

    mailbox: object
    to: list[str]
    subject: str
    text: str
    html: str
    attachments: list = field(default_factory=list)  # stored Attachment objects to send along
    key: str = ''  # the same key sends it once, however often it is retried


AUTOMATIC_PRECEDENCE = {'bulk', 'junk', 'list', 'auto_reply'}
AUTOREPLY_HEADERS = {'x-autoreply', 'x-autorespond', 'x-autoresponse'}


def is_automatic(headers) -> bool:
    """Auto-Submitted other than "no" (RFC 3834), a bulk/list Precedence or an X-Autoreply header."""
    values = {str(name).lower(): ' '.join(map(str, value)) if isinstance(value, list) else str(value)
              for name, value in dict(headers or {}).items()}
    return (values.get('auto-submitted', 'no').strip().lower() not in ('', 'no')
            or values.get('precedence', '').strip().lower() in AUTOMATIC_PRECEDENCE
            or bool(AUTOREPLY_HEADERS & values.keys()))


def within_limits(attachments: list[InboundAttachment]) -> tuple[list[InboundAttachment], list[str]]:
    """The attachments to keep, and the names of those left out for their size or number."""
    kept, skipped, total = [], [], 0
    for attachment in attachments:
        size = len(attachment.content)
        if len(kept) >= MAX_ATTACHMENTS or size > MAX_ATTACHMENT_BYTES or total + size > MAX_ATTACHMENTS_BYTES:
            skipped.append(attachment.filename)
            continue
        kept.append(attachment)
        total += size
    return kept, skipped
