"""The inbox's folders, as conversations."""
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


def _has(**filters):
    return Exists(Email.objects.filter(thread=OuterRef('pk'), **filters))


def threads(folder: str, mailbox=None, search: str = ''):
    queryset = Thread.objects.select_related('mailbox')
    if mailbox is not None:
        queryset = queryset.filter(mailbox=mailbox)
    queryset = {
        'inbox': lambda q: q.filter(_has(direction=Direction.INCOMING), is_archived=False, is_spam=False),
        'drafts': lambda q: q.filter(_has(status=Status.DRAFT)),
        'sent': lambda q: q.filter(Exists(Email.objects.filter(thread=OuterRef('pk'), direction=Direction.OUTGOING)
                                          .exclude(status=Status.DRAFT)), is_spam=False),
        'archive': lambda q: q.filter(is_archived=True, is_spam=False),
        'spam': lambda q: q.filter(is_spam=True),
    }[folder if folder in FOLDERS else 'inbox'](queryset)
    if search:
        matches = Email.objects.filter(thread=OuterRef('pk')).filter(
            Q(from_email__icontains=search) | Q(from_name__icontains=search) | Q(body_text__icontains=search),
            is_private=False,
        )
        queryset = queryset.filter(Q(subject__icontains=search) | Exists(matches))
    return queryset.order_by('-last_message_at', '-created_at')


def unread_count(mailbox=None) -> int:
    return threads('inbox', mailbox).filter(unread_count__gt=0).count()


def counts(mailbox=None) -> dict[str, int]:
    return {'inbox': unread_count(mailbox), 'drafts': threads('drafts', mailbox).count()}
