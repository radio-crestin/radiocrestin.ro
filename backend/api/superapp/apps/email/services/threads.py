"""Which conversation an email belongs to, and keeping a conversation's summary up to date."""
import re

from django.utils import timezone

from ..models import Direction, Email, Status, Thread

REPLY_PREFIX = re.compile(r'^\s*((re|fw|fwd|aw|sv|wg|tr|răspuns|redirecționare)\s*(\[\d+\])?\s*:\s*)+', re.IGNORECASE)


def subject_key(subject: str) -> str:
    return REPLY_PREFIX.sub('', subject or '').strip().lower()[:255]


def one_line(text: str) -> str:
    return ' '.join((text or '').split())


def snippet(email_obj) -> str:
    if email_obj.is_private:
        return ''
    from .safe_html import to_text
    return one_line(email_obj.body_text or to_text(email_obj.body_html))[:200]


def create(mailbox, subject: str, participants: list[str], contact=None, provider_thread_id: str = '') -> Thread:
    return Thread.objects.create(
        mailbox=mailbox, subject=one_line(subject)[:255], subject_key=subject_key(subject),
        participants=sorted({address.lower() for address in participants}), contact=contact,
        provider_thread_id=provider_thread_id,
    )


def id_forms(values) -> set[str]:
    """Message-IDs as they may be stored: with and without their angle brackets."""
    bare = {value.strip().strip('<>') for value in values if value and value.strip().strip('<>')}
    return bare | {f'<{value}>' for value in bare}


def for_incoming(mailbox, message) -> Thread | None:
    """The conversation a received message answers, by its In-Reply-To/References or the provider's thread.
    Never by subject: anyone can write "Re:" and a subject, and would land in someone else's conversation."""
    ids = id_forms([message.in_reply_to, *message.references])
    if ids:
        known = (Email.objects.filter(mailbox=mailbox, message_id__in=ids).exclude(thread=None)
                 .select_related('thread').order_by('-created_at').first())
        if known:
            return known.thread
    if message.provider_thread_id:
        thread = Thread.objects.filter(mailbox=mailbox, provider_thread_id=message.provider_thread_id).first()
        if thread:
            return thread
    return None


def add(thread: Thread, email_obj) -> None:
    """Counts a new email in its conversation: time, preview, people, unread mail; new mail unarchives it."""
    if email_obj.status == Status.DRAFT:
        return
    thread.last_message_at = email_obj.received_at or email_obj.sent_at or timezone.now()
    thread.snippet = snippet(email_obj)
    people = {*thread.participants, email_obj.from_email.lower(), *(a.lower() for a in email_obj.recipients)}
    thread.participants = sorted(people)
    if email_obj.direction == Direction.INCOMING:
        thread.is_archived = False
        if email_obj.read_at is None:
            thread.unread_count += 1
    thread.save(update_fields=['last_message_at', 'snippet', 'participants', 'is_archived', 'unread_count', 'updated_at'])


def mark_read(thread: Thread) -> None:
    thread.emails.filter(direction=Direction.INCOMING, read_at=None).update(read_at=timezone.now())
    if thread.unread_count:
        thread.unread_count = 0
        thread.save(update_fields=['unread_count', 'updated_at'])


def mark_unread(thread: Thread) -> None:
    last = thread.emails.filter(direction=Direction.INCOMING).order_by('-created_at').first()
    if last:
        Email.objects.filter(pk=last.pk).update(read_at=None)
        thread.unread_count = 1
        thread.save(update_fields=['unread_count', 'updated_at'])
