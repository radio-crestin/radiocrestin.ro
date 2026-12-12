"""The inbox's folders, as conversations: each folder's condition (the admin's list views), the search, and the
folder a conversation lives in."""
from django.db.models import Exists, OuterRef, Q
from django.utils.translation import gettext_lazy as _

from ..models import Direction, Email, Status, Thread

FOLDERS = {
    'inbox': _('Inbox'),
    'drafts': _('Drafts'),
    'sent': _('Sent'),
    'archive': _('Archive'),
    'spam': _('Spam'),
}
DEFAULT = 'inbox'


def _has(**filters):
    return Exists(Email.objects.filter(thread=OuterRef('pk'), **filters))


def _sent():
    return Exists(Email.objects.filter(thread=OuterRef('pk'), direction=Direction.OUTGOING).exclude(status=Status.DRAFT))


def q(folder: str) -> Q:
    """The conversations of a folder: Inbox has received mail and is neither archived nor spam; Drafts has an
    unsent draft; Sent has mail we sent (not spam); Archive is archived (not spam); Spam is spam."""
    return {
        'inbox': lambda: Q(_has(direction=Direction.INCOMING), is_archived=False, is_spam=False),
        'drafts': lambda: Q(_has(status=Status.DRAFT)),
        'sent': lambda: Q(_sent(), is_spam=False),
        'archive': lambda: Q(is_archived=True, is_spam=False),
        'spam': lambda: Q(is_spam=True),
    }[folder if folder in FOLDERS else DEFAULT]()


def search(queryset, term: str):
    """Conversations whose subject, or one of whose emails' sender or text, holds `term` (never a sign-in email's)."""
    term = (term or '').strip()[:200]
    if not term:
        return queryset
    matches = Email.objects.filter(thread=OuterRef('pk')).filter(
        Q(from_email__icontains=term) | Q(from_name__icontains=term) | Q(body_text__icontains=term),
        is_private=False,
    )
    return queryset.filter(Q(subject__icontains=term) | Exists(matches))


def threads(folder: str, mailbox=None, term: str = ''):
    queryset = Thread.objects.select_related('mailbox').filter(q(folder))
    if mailbox is not None:
        queryset = queryset.filter(mailbox=mailbox)
    return search(queryset, term).order_by('-last_message_at', '-created_at')


def home(thread: Thread) -> str:
    """The folder a conversation lives in: Spam, Archive, else Inbox when it holds received mail, Sent when we wrote
    it, Drafts while it is only a draft."""
    if thread.is_spam:
        return 'spam'
    if thread.is_archived:
        return 'archive'
    emails = thread.emails.all()
    if emails.filter(direction=Direction.INCOMING).exists():
        return 'inbox'
    return 'sent' if emails.exclude(status=Status.DRAFT).exists() else 'drafts'


def unread_count(mailbox=None) -> int:
    return threads('inbox', mailbox).filter(unread_count__gt=0).count()


def counts(mailbox=None) -> dict[str, int]:
    return {'inbox': unread_count(mailbox), 'drafts': threads('drafts', mailbox).count()}
