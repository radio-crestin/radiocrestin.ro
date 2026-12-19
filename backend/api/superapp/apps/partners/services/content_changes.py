"""A station owner's articles and announcements: what it sends waits for staff's approval before listeners see it.

- An article (radio_crestin `Posts`) is its station's: read from the RSS feed, or written by the owner. A new one is
  kept hidden until approved; changes to one listeners see wait in a `ContentChange` while the article stays as it
  is. Once approved, the owner's version stands for good: the feed reader no longer changes its title, text or date
  (`Posts.owner_edited_at`), and the nightly cleanup keeps it.
- An announcement the owner writes (`Announcement.owner`) shows inside its own stations only (placement "Inside a
  station"): a new one is a draft until approved, then active; changes to an active one wait as an article's do.
- One version waits per article or announcement: a newer one replaces it. Something not shown yet (new, or never
  approved) changes at once in its row, still hidden, and its request waits with the new values.
- What only takes away needs no approval: hiding an article (and showing again one listeners saw before, that the
  owner hid: never one the team hid, `Posts.hidden_by`), stopping an announcement.
- The team gets an email per version waiting (TEAM_EMAIL_DELAY after it was sent, so quick fixes make one email);
  the owner's login gets one when staff approve or reject it (tasks/content_changes.py).
"""
from __future__ import annotations

import logging
import secrets
from datetime import datetime, timedelta, timezone as dt_timezone

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.text import slugify

from superapp.apps.radio_crestin.models import (
    ActionType, AgreementKind, Announcement, AnnouncementStatus, HiddenBy, Placement, PostSource, Posts, StationOwner,
)

from ..models import ContentAction, ContentChange, ContentChangeStatus, ContentKind, PartnerAccount

logger = logging.getLogger(__name__)

POST_FIELDS = ('title', 'description', 'link', 'published')
ANNOUNCEMENT_FIELDS = ('title', 'body_markdown', 'action_label', 'action_url', 'starts_at', 'ends_at', 'stations')
DATE_FIELDS = ('published', 'starts_at', 'ends_at')
MAX_PENDING = 20  # versions waiting at once per owner
WAITING_COUNT_KEY = 'partners:content-to-approve'  # staff's sidebar count (radio_crestin sidebar.py)
TEAM_EMAIL_DELAY = timedelta(minutes=5)


class TooManyPending(Exception):
    """The owner has MAX_PENDING versions waiting already."""


class AlreadyDecided(Exception):
    """Someone approved or rejected it first, or a newer version replaced it."""


# Values ------------------------------------------------------------------------------------------------------------

def _stored(name: str, value):
    """A value as `ContentChange.data` keeps it: dates as ISO text, stations as their sorted ids."""
    if name == 'stations':
        return sorted(station.pk if hasattr(station, 'pk') else int(station) for station in value or ())
    if isinstance(value, datetime):
        # To the minute, in UTC: the form's date field holds minutes, the feed's dates seconds and more.
        return value.astimezone(dt_timezone.utc).replace(second=0, microsecond=0).isoformat()
    return '' if value is None and name not in DATE_FIELDS else value


def _read(name: str, value):
    if name in DATE_FIELDS:
        return parse_datetime(value) if value else None
    return value


def kind_of(target) -> str:
    return ContentKind.POST if isinstance(target, Posts) else ContentKind.ANNOUNCEMENT


def fields_of(kind: str) -> tuple[str, ...]:
    return POST_FIELDS if kind == ContentKind.POST else ANNOUNCEMENT_FIELDS


def values_of(target) -> dict:
    """What the row holds now, as `ContentChange.data` keeps it."""
    found = {}
    for name in fields_of(kind_of(target)):
        value = list(target.stations.all()) if name == 'stations' else getattr(target, name)
        found[name] = _stored(name, value)
    return found


def stored(kind: str, values: dict) -> dict:
    return {name: _stored(name, values.get(name)) for name in fields_of(kind)}


def readable(kind: str, data: dict) -> dict:
    """`ContentChange.data` as the row's values (dates as datetimes)."""
    return {name: _read(name, data.get(name)) for name in fields_of(kind) if name in data}


def changed_fields(change: ContentChange) -> list[str]:
    """The fields this version changes (every field of a new one)."""
    if change.action == ContentAction.CREATE or not change.before:
        return [name for name in fields_of(change.kind) if change.data.get(name) not in ('', None, [])]
    return [name for name in fields_of(change.kind) if change.data.get(name) != change.before.get(name)]


# What listeners see ------------------------------------------------------------------------------------------------

def is_public(target) -> bool:
    """Approved at least once: an article from the feed or approved; an active announcement."""
    if isinstance(target, Posts):
        return target.source == PostSource.FEED or target.owner_edited_at is not None
    return target.status == AnnouncementStatus.ACTIVE


def apply(target, values: dict):
    """Writes the values into the row (an announcement's button follows its link)."""
    stations = values.get('stations')
    for name, value in values.items():
        if name != 'stations':
            setattr(target, name, value if value is not None or name in DATE_FIELDS else '')
    if isinstance(target, Announcement):
        target.action_type = ActionType.EXTERNAL if target.action_url else ActionType.NONE
    target.save()
    if stations is not None:
        target.stations.set(stations)


# Waiting versions --------------------------------------------------------------------------------------------------

def _target_filter(target) -> dict:
    return {'post': target} if isinstance(target, Posts) else {'announcement': target}


def pending_for(target) -> ContentChange | None:
    return ContentChange.objects.filter(status=ContentChangeStatus.PENDING, **_target_filter(target)).first()


def latest_for(target) -> ContentChange | None:
    """Its newest version that was not replaced: waiting, approved or rejected."""
    return (ContentChange.objects.filter(**_target_filter(target)).exclude(status=ContentChangeStatus.REPLACED)
            .order_by('-created_at', '-pk').first())


def pending_count(owner: StationOwner) -> int:
    return ContentChange.objects.filter(owner=owner, status=ContentChangeStatus.PENDING).count()


def waiting_count() -> int:
    """Every owner's versions waiting: staff's sidebar count, kept a minute and forgotten when one is sent or
    decided."""
    return ContentChange.objects.filter(status=ContentChangeStatus.PENDING).count()


def _forget_waiting_count():
    transaction.on_commit(lambda: cache.delete(WAITING_COUNT_KEY))


def _locked(target):
    return type(target)._base_manager.select_for_update().get(pk=target.pk)


@transaction.atomic
def submit(owner: StationOwner, user, target, values: dict) -> ContentChange | None:
    """The owner's version of an article or an announcement, for staff's approval: a new version waiting (it
    replaces the one waiting before). Something listeners don't see yet takes the values at once. None when it
    changes nothing listeners see (and nothing waits any more)."""
    target = _locked(target)
    kind = kind_of(target)
    _forget_waiting_count()
    pending = ContentChange.objects.select_for_update().filter(
        status=ContentChangeStatus.PENDING, **_target_filter(target)).first()
    public = is_public(target)
    data = stored(kind, values)
    if public and data == values_of(target):
        if pending is not None:
            pending.status = ContentChangeStatus.REPLACED
            pending.save(update_fields=['status'])
        return None
    if pending is None and pending_count(owner) >= MAX_PENDING:
        raise TooManyPending
    before = values_of(target) if public else {}
    if not public:
        apply(target, readable(kind, data))
    if pending is not None:
        pending.status = ContentChangeStatus.REPLACED
        pending.save(update_fields=['status'])
    change = ContentChange.objects.create(
        owner=owner, kind=kind, action=ContentAction.CHANGE if public else ContentAction.CREATE,
        data=data, before=before, submitted_by=user, **_target_filter(target))
    _after_commit(lambda: _queue_team_email(change.pk))
    return change


def prepare_post(post: Posts):
    """A new article of the owner's: hidden until approved (`submit` sends it)."""
    post.source = PostSource.OWNER
    post.hidden = True


def new_announcement_slug(stations) -> str:
    """A unique slug for a partner's announcement: its first station's, and a random tail."""
    first = next(iter(stations), None)
    base = slugify(getattr(first, 'slug', '') or 'anunt')[:80].strip('-') or 'anunt'
    while True:
        slug = f'{base}-{secrets.token_hex(3)}'
        if not Announcement.objects.filter(slug=slug).exists():
            return slug


def prepare_announcement(announcement: Announcement, owner: StationOwner, stations):
    """A new announcement of the owner's: inside its stations, a draft until approved."""
    announcement.owner = owner
    announcement.placement = Placement.STATION
    announcement.status = AnnouncementStatus.DRAFT
    announcement.slug = announcement.slug or new_announcement_slug(stations)
    announcement.action_type = ActionType.EXTERNAL if announcement.action_url else ActionType.NONE


# Staff's decision --------------------------------------------------------------------------------------------------

@transaction.atomic
def approve(change: ContentChange, user) -> ContentChange:
    """Listeners see this version: its values go into the row; a new article shows, a new announcement turns
    active; an article keeps its owner's version against the feed from now on."""
    change = ContentChange.objects.select_for_update().get(pk=change.pk)
    if not change.is_pending:
        raise AlreadyDecided
    target = _locked(change.target)
    values = readable(change.kind, change.data)
    if isinstance(target, Posts):
        target.owner_edited_at = timezone.now()
        if change.action == ContentAction.CREATE:
            target.hidden, target.hidden_by = False, ''
    elif change.action == ContentAction.CREATE:
        target.status = AnnouncementStatus.ACTIVE
    apply(target, values)
    _decide(change, user, ContentChangeStatus.APPROVED)
    return change


@transaction.atomic
def reject(change: ContentChange, user, reason: str) -> ContentChange:
    """Listeners keep seeing what they saw (a new one stays hidden); the owner reads why."""
    change = ContentChange.objects.select_for_update().get(pk=change.pk)
    if not change.is_pending:
        raise AlreadyDecided
    change.reason = reason.strip()
    _decide(change, user, ContentChangeStatus.REJECTED)
    return change


def _decide(change: ContentChange, user, status: str):
    _forget_waiting_count()
    change.status = status
    change.decided_by = user
    change.decided_at = timezone.now()
    change.save(update_fields=['status', 'reason', 'decided_by', 'decided_at'])
    change_id = change.pk
    _after_commit(lambda: _queue_decision_email(change_id))


# What needs no approval --------------------------------------------------------------------------------------------

def can_show_again(post: Posts) -> bool:
    """One the owner hid itself, that listeners saw before (never one the team hid, nor a new one waiting)."""
    return post.hidden and post.hidden_by == HiddenBy.OWNER and is_public(post)


def hide(post: Posts):
    if post.hidden:
        return  # hidden already (by the team, it stays theirs)
    Posts.objects.filter(pk=post.pk).update(hidden=True, hidden_by=HiddenBy.OWNER, updated_at=timezone.now())
    post.hidden, post.hidden_by = True, HiddenBy.OWNER


def show_again(post: Posts):
    if not can_show_again(post):
        return
    Posts.objects.filter(pk=post.pk).update(hidden=False, hidden_by='', updated_at=timezone.now())
    post.hidden, post.hidden_by = False, ''


def can_stop(announcement: Announcement, now=None) -> bool:
    """Active and not over yet (running, or starting later)."""
    now = now or timezone.now()
    return announcement.is_active and (announcement.ends_at is None or announcement.ends_at > now)


def stop(announcement: Announcement):
    """Ends it now: listeners stop seeing it at once."""
    if not can_stop(announcement):
        return
    now = timezone.now()
    announcement.ends_at = now if announcement.starts_at <= now else announcement.starts_at
    announcement.save(update_fields=['ends_at', 'updated_at'])


# Emails ------------------------------------------------------------------------------------------------------------

def email_team(change_id: int) -> str:
    """The team's notice of a version waiting: 'sent', or why not (decided or replaced meanwhile: nothing)."""
    from superapp.apps.radio_crestin.services import contact_notify

    from . import emails

    change = ContentChange.objects.select_related('owner', 'post__station', 'submitted_by').filter(pk=change_id).first()
    if change is None or not change.is_pending:
        return 'nothing'
    if change.team_emailed_at is not None:
        return 'sent already'
    if not contact_notify.recipients():
        return 'off'
    reply_to = change.submitted_by.email if change.submitted_by_id else ''
    emails.send(emails.content_team(change, reply_to))
    ContentChange.objects.filter(pk=change.pk).update(team_emailed_at=timezone.now())
    return 'sent'


def owner_login(owner: StationOwner) -> PartnerAccount | None:
    """The owner's login, once it finished its first steps."""
    return (PartnerAccount.objects.select_related('user')
            .filter(agreement__owner=owner, agreement__kind=AgreementKind.STATION, onboarded_at__isnull=False,
                    user__is_active=True).first())


def email_decision(change_id: int) -> str:
    """Staff's decision to the owner's login: 'sent', or why not."""
    from . import emails

    change = ContentChange.objects.select_related('owner', 'post__station').filter(pk=change_id).first()
    if change is None or change.status not in (ContentChangeStatus.APPROVED, ContentChangeStatus.REJECTED):
        return 'nothing'
    account = owner_login(change.owner)
    if account is None or not account.user.email:
        return 'off'
    emails.send(emails.content_decision(change, account))
    return 'sent'


def _after_commit(queue):
    def run():
        try:
            queue()
        except Exception as error:  # the decision is saved; the email is a convenience
            logger.error('Could not queue a content change email: %s', error)

    transaction.on_commit(run)


def _queue_team_email(change_id: int):
    from ..tasks.content_changes import send_team_email

    send_team_email.apply_async((change_id,), countdown=int(TEAM_EMAIL_DELAY.total_seconds()))


def _queue_decision_email(change_id: int):
    from ..tasks.content_changes import send_decision_email

    send_decision_email.delay(change_id)
