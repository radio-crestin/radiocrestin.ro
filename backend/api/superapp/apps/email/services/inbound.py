"""Receiving: a message from a connector becomes an Email in its conversation, then is forwarded.

A received email is stored as data only. Its text, HTML and files are never rendered as templates,
evaluated, converted or opened; the inbox shows them through safe_html and the attachment view.
"""
import logging

from django.db import IntegrityError, transaction
from django.utils import timezone

from .. import connectors, signals
from ..connectors import InboundMessage
from ..models import Direction, Email, Mailbox, Status
from . import attachments, contacts, outbox, relay, threads

logger = logging.getLogger(__name__)


def is_known(mailbox: Mailbox, provider_id: str) -> bool:
    """Whether the message is stored, by the id its provider gave it: never by a header the sender chose."""
    return bool(provider_id) and Email.objects.filter(mailbox=mailbox, provider_id=provider_id).exists()


def receive(mailbox: Mailbox, message: InboundMessage, *, forward: bool = True) -> Email | None:
    """Stores a received message once; None when it was already stored."""
    if is_known(mailbox, message.provider_id):
        return None
    try:
        with transaction.atomic():
            email_obj = _store(mailbox, message)
    except IntegrityError:
        return None  # stored meanwhile by the webhook's sync or the scheduled one
    transaction.on_commit(lambda: _after_receive(email_obj.pk, forward))
    return email_obj


def _store(mailbox: Mailbox, message: InboundMessage) -> Email:
    original = relay.original_for(mailbox, message)
    if original:
        return _store_answer(mailbox, message, original)
    contact = contacts.upsert(message.from_email, message.from_name)
    thread = threads.for_incoming(mailbox, message) or threads.create(
        mailbox, message.subject, [message.from_email, *message.to, *message.cc], contact=contact,
        provider_thread_id=message.provider_thread_id,
    )
    if message.is_spam and not thread.is_spam:
        thread.is_spam = True
        thread.save(update_fields=['is_spam', 'updated_at'])
    email_obj = Email.objects.create(
        mailbox=mailbox, thread=thread, direction=Direction.INCOMING, status=Status.RECEIVED,
        message_id=message.message_id[:255], in_reply_to=message.in_reply_to[:255],
        references=' '.join(message.references), provider_id=message.provider_id[:64],
        from_email=message.from_email[:254], from_name=message.from_name[:255],
        to_emails=message.to, cc_emails=message.cc, reply_to_emails=message.reply_to,
        subject=threads.one_line(message.subject)[:255], body_text=message.text, body_html=message.html,
        received_at=message.received_at or timezone.now(), contact=contact,
        metadata={key: value for key, value in (('skipped_attachments', message.skipped_attachments),
                                                ('automatic', message.is_automatic),
                                                ('provider_inbox_id', message.provider_inbox_id)) if value},
    )
    for item in message.attachments:
        attachments.save(email_obj, filename=item.filename, content=item.content, content_type=item.content_type,
                         content_id=item.content_id, is_inline=item.is_inline)
    threads.add(thread, email_obj)
    return email_obj


def _store_answer(mailbox: Mailbox, message: InboundMessage, original: Email) -> Email:
    """A forward address answering a forward: kept (read, out of the conversation's view) so it is handled once,
    and its reply queued to the sender in the mailbox's name, in the same transaction."""
    email_obj = Email.objects.create(
        mailbox=mailbox, thread=original.thread, direction=Direction.INCOMING, status=Status.RECEIVED,
        message_id=message.message_id[:255], in_reply_to=message.in_reply_to[:255],
        references=' '.join(message.references), provider_id=message.provider_id[:64],
        from_email=message.from_email[:254], from_name=message.from_name[:255],
        to_emails=message.to, cc_emails=message.cc, reply_to_emails=message.reply_to,
        subject=threads.one_line(message.subject)[:255], body_text=message.text, body_html=message.html,
        received_at=message.received_at or timezone.now(), read_at=timezone.now(),
        metadata={'answers_forward_of': str(original.pk)},
    )
    for item in message.attachments:
        attachments.save(email_obj, filename=item.filename, content=item.content, content_type=item.content_type,
                         content_id=item.content_id, is_inline=item.is_inline)
    reply = relay.answer(original, email_obj, message.reply_text)
    email_obj.metadata = {**email_obj.metadata, 'answered_as': str(reply.pk) if reply else ''}
    email_obj.save(update_fields=['metadata', 'updated_at'])
    return email_obj


def _after_receive(email_id, forward: bool) -> None:
    email_obj = Email.objects.select_related('mailbox', 'thread').get(pk=email_id)
    if 'answers_forward_of' in email_obj.metadata:
        _send_answer(email_obj)
        return
    signals.email_received.send(sender=Email, email=email_obj)
    if forward and email_obj.mailbox.forward_addresses() and not email_obj.thread.is_spam:
        from ..tasks import forward_email
        forward_email.delay(str(email_obj.pk))


def _send_answer(email_obj: Email) -> None:
    reply = Email.objects.select_related('mailbox').filter(pk=email_obj.metadata.get('answered_as') or None).first()
    if reply is None or reply.status != Status.QUEUED:
        return  # a draft waits in Drafts for someone to check and send it
    try:
        outbox.deliver(reply)
    except Exception as error:  # recorded on the reply: the inbox shows it failed, with "Send again"
        logger.warning('Answer %s by email from %s not sent: %s', reply.pk, email_obj.from_email, error)


def record(mailbox: Mailbox, *, from_email: str, from_name: str = '', subject: str = '', text: str = '',
           html: str = '', files=(), metadata: dict | None = None) -> Email:
    """A message that reached the platform another way (a contact form), kept as a received email to reply to."""
    message = InboundMessage(
        from_email=from_email, from_name=from_name, to=[mailbox.email], subject=subject, text=text, html=html,
        attachments=[connectors.InboundAttachment(filename=name, content_type=kind, content=content)
                     for name, content, kind in files],
    )
    with transaction.atomic():
        email_obj = _store(mailbox, message)
        if metadata:
            email_obj.metadata = {**email_obj.metadata, **metadata}
            email_obj.save(update_fields=['metadata', 'updated_at'])
    transaction.on_commit(lambda: signals.email_received.send(sender=Email, email=email_obj))
    return email_obj


def sync(mailbox: Mailbox) -> int:
    """Stores the mailbox's new messages from its connector; how many were new."""
    started = timezone.now()
    count, all_loaded = 0, True
    for candidate in connectors.fetch_new(mailbox):
        if is_known(mailbox, candidate.provider_id):
            continue
        try:
            message = candidate.load()
        except connectors.ConnectorError as error:
            logger.warning('Message %s of %s not loaded: %s', candidate.provider_id, mailbox.email, error)
            all_loaded = False
            continue
        if receive(mailbox, message):
            count += 1
    if all_loaded:  # otherwise the next sync looks again from the same time
        Mailbox.objects.filter(pk=mailbox.pk).update(last_synced_at=started)
        mailbox.last_synced_at = started
    return count
