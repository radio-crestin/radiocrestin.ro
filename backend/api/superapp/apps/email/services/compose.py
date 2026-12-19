"""The composer: a reply's or forward's starting values, and saving or sending what the team wrote."""
from dataclasses import dataclass, field

from django.utils.html import escape

from ..models import Email, Kind, Status
from . import attachments, forwarding, mailboxes, outbox, safe_html

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_UPLOADS_BYTES = 25 * 1024 * 1024


@dataclass
class Values:
    mailbox: object
    to: list[str] = field(default_factory=list)
    cc: list[str] = field(default_factory=list)
    bcc: list[str] = field(default_factory=list)
    subject: str = ''
    html: str = ''
    kind: str = Kind.NEW
    parent: Email | None = None


def with_prefix(prefix: str, subject: str) -> str:
    return subject if subject.lower().startswith(prefix.lower()) else f'{prefix} {subject}'.strip()


def _quote(parent: Email) -> str:
    when = parent.received_at or parent.sent_at or parent.created_at
    sender = f'{parent.from_name} <{parent.from_email}>' if parent.from_name else parent.from_email
    body = parent.body_text or safe_html.to_text(parent.body_html)
    return (f'<p><br></p><p>{escape(f"On {when:%Y-%m-%d %H:%M}, {sender} wrote:")}</p>'
            f'<blockquote>{safe_html.text_to_html(body)}</blockquote>')


def reply(parent: Email, reply_all: bool = False) -> Values:
    own = mailboxes.own_addresses()
    if parent.is_incoming:
        to = parent.reply_to_emails or [parent.from_email]
    else:
        to = parent.to_emails
    cc = []
    if reply_all:
        taken = {address.lower() for address in to} | own
        cc = [a for a in [*parent.to_emails, *parent.cc_emails] if a.lower() not in taken]
    return Values(
        mailbox=parent.mailbox, to=list(to), cc=cc, subject=with_prefix('Re:', parent.subject),
        html='' if parent.is_private else _quote(parent), kind=Kind.REPLY_ALL if reply_all else Kind.REPLY,
        parent=parent,
    )


def forward(parent: Email) -> Values:
    return Values(
        mailbox=parent.mailbox, subject=with_prefix('Fwd:', parent.subject),
        html='' if parent.is_private else forwarding.forwarded_html(parent), kind=Kind.FORWARD, parent=parent,
    )


def save(draft: Email | None, values: Values, uploads=(), remove_ids=()) -> Email:
    """Creates or updates the draft from the composer; HTML is cut down to bold, italic and paragraphs."""
    html = safe_html.composed(values.html)
    text = safe_html.to_text(html)
    if draft is None:
        draft = outbox.create(
            values.mailbox, to=values.to, cc=values.cc, bcc=values.bcc, subject=values.subject, text=text,
            html=html, parent=values.parent, kind=values.kind, status=Status.DRAFT,
        )
        if values.kind == Kind.FORWARD and values.parent is not None and not values.parent.is_private:
            for attachment in values.parent.attachments.all():
                attachments.copy(attachment, draft)
    else:
        draft.to_emails, draft.cc_emails, draft.bcc_emails = values.to, values.cc, values.bcc
        draft.subject = ' '.join(values.subject.split())[:255]
        draft.body_html, draft.body_text = html, text
        if draft.mailbox_id != values.mailbox.pk:
            draft.mailbox, draft.from_email, draft.from_name = values.mailbox, values.mailbox.email, values.mailbox.name
        draft.save()
    for item in draft.attachments.filter(pk__in=list(remove_ids)):
        item.file.delete(save=False)
        item.delete()
    for upload in uploads:
        attachments.save(draft, filename=upload.name, content=upload.read(), content_type=upload.content_type)
    return draft
