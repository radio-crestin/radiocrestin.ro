"""Sending: an outgoing Email is created (as a draft, or queued), then delivered by its mailbox's connector."""
import logging
from datetime import timedelta
from email.utils import make_msgid

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from .. import connectors
from ..models import Direction, Email, Kind, Mailbox, Sending, Status
from . import attachments, safe_html, threads

MAX_REFERENCES_CHARS = 2000
logger = logging.getLogger(__name__)


def _threading(parent: Email | None, kind: str) -> tuple[str, str]:
    """In-Reply-To and References of a reply, so the recipient's mail app keeps the conversation together."""
    if parent is None or kind == Kind.FORWARD or not parent.message_id:
        return '', ''
    references = ' '.join([*parent.references.split(), parent.message_id])[-MAX_REFERENCES_CHARS:]
    return parent.message_id, references.strip()


def create(mailbox: Mailbox, *, to=(), subject: str = '', text: str = '', html: str = '', cc=(), bcc=(),
           reply_to=(), headers: dict | None = None, parent: Email | None = None, kind: str = Kind.NEW,
           thread=None, status: str = Status.QUEUED, is_private: bool = False, from_name: str | None = None,
           metadata: dict | None = None) -> Email:
    subject = threads.one_line(subject)[:255]
    if thread is None and parent is not None and kind != Kind.FORWARD:
        thread = parent.thread
    if thread is None:
        thread = threads.create(mailbox, subject, [*to, *cc])
    in_reply_to, references = _threading(parent, kind)
    return Email.objects.create(
        mailbox=mailbox, thread=thread, direction=Direction.OUTGOING, status=status, kind=kind, parent=parent,
        message_id=make_msgid(domain=mailbox.domain), in_reply_to=in_reply_to, references=references,
        from_email=mailbox.email, from_name=mailbox.name if from_name is None else from_name[:255],
        to_emails=list(to), cc_emails=list(cc), bcc_emails=list(bcc), reply_to_emails=list(reply_to),
        subject=subject, body_text=text or safe_html.to_text(html), body_html=html, headers=headers or {},
        is_private=is_private, metadata=metadata or {},
    )


def deliver(email_obj: Email) -> Email:
    """Sends a queued (or failed) email once; raises the connector's error after recording it."""
    waiting = [Status.QUEUED] if email_obj.is_private else [Status.QUEUED, Status.FAILED]
    claimed = Email.objects.filter(pk=email_obj.pk, status__in=waiting).update(
        status=Status.SENDING, error_message='', updated_at=timezone.now(),
    )
    if not claimed:
        raise ValueError(f'Email {email_obj.pk} is not waiting to be sent')
    email_obj.status = Status.SENDING
    try:
        result = connectors.send(email_obj)
    except Exception as error:
        email_obj.status = Status.FAILED
        email_obj.error_message = str(error)[:2000]
        raise
    else:
        email_obj.status = Status.SENT
        email_obj.sent_at = timezone.now()
        email_obj.provider_id = result.provider_id[:64]
        email_obj.message_id = (result.message_id or email_obj.message_id)[:255]
    finally:
        if email_obj.is_private:  # sent or not, a sign-in code is never kept (nor sent again)
            email_obj.body_text = email_obj.body_html = ''
            attachments.delete_all(email_obj)
        email_obj.save()
    threads.add(email_obj.thread, email_obj)
    return email_obj


AWAITING_DELIVERY = timedelta(minutes=2)


def send_later(email_obj: Email) -> Email:
    """Queues a draft (or a failed email) and sends it in the background: the page returns at once and
    shows it on its way. Without a worker, deliver_queued sends it a few minutes later."""
    if not email_obj.to_emails and not email_obj.cc_emails and not email_obj.bcc_emails:
        raise ValueError('An email needs at least one recipient')
    queued = Email.objects.filter(pk=email_obj.pk, status__in=[Status.DRAFT, Status.FAILED], is_private=False).update(
        status=Status.QUEUED, error_message='', updated_at=timezone.now(),
    )
    if not queued:
        raise ValueError(f'Email {email_obj.pk} cannot be sent again')
    email_obj.status = Status.QUEUED
    transaction.on_commit(lambda: _start_sending(email_obj.pk))
    return email_obj


def _start_sending(pk) -> None:
    from .. import tasks
    try:
        tasks.send_email.delay(str(pk))
    except Exception as error:
        logger.warning('Could not start sending %s now (deliver_queued will): %s', pk, error)


def on_its_way(email_obj: Email) -> bool:
    """Still being sent, or sent a moment ago by a provider that reports delivery (Telnyx)."""
    if email_obj.status in (Status.QUEUED, Status.SENDING):
        return True
    return (email_obj.status == Status.SENT and email_obj.mailbox.sending == Sending.TELNYX
            and bool(email_obj.sent_at) and timezone.now() - email_obj.sent_at < AWAITING_DELIVERY)


def status_label(email_obj: Email) -> str:
    return _('Sending…') if email_obj.status in (Status.QUEUED, Status.SENDING) else email_obj.get_status_display()


def send_draft(draft: Email) -> Email:
    if not draft.to_emails and not draft.cc_emails and not draft.bcc_emails:
        raise ValueError('An email needs at least one recipient')
    Email.objects.filter(pk=draft.pk, status=Status.DRAFT).update(status=Status.QUEUED)
    draft.status = Status.QUEUED
    return deliver(draft)
