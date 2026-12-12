"""A station owner's reviews: the reviews of its stations that the public sees (verified), its public replies, and
the emails they cause.

- The reviewer who left an address gets the reply by email 10 minutes after it is published or edited (so a quick
  fix goes out in the same email), with the latest text, and at most one reply email a day per address: anyone can
  type any address on a review, so the email never repeats the review's text and carries the "not me / stop" link
  (radio_crestin services/reviewer_email.py).
- The owner's login gets an email for each new review with a message on its stations (radio_crestin's
  `review_written` signal), unless turned off (`PartnerAccount.review_emails`), and at most 20 a day: past that,
  "Reviews" shows them.
- Unopened: a review with a message the owner hasn't opened yet (`Reviews.owner_opened_at`, set the first time the
  owner opens its page in the admin; staff opening it in their own admin don't count). Their number is the badge on
  the owner's "Reviews" entry (`unopened_count`), kept in the cache and forgotten when a review of its stations is
  saved or opened. Star-only ratings (song likes included) have nothing to open: never unopened.
"""
import logging
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone

from superapp.apps.radio_crestin.models import AgreementKind, Reviews, StationOwner, Stations
from superapp.apps.radio_crestin.services import review_replies

from ..models import PartnerAccount

logger = logging.getLogger(__name__)

REPLY_EMAIL_DELAY = timedelta(minutes=10)
MAX_REVIEW_EMAILS_PER_DAY = 20
ROMANIA = ZoneInfo('Europe/Bucharest')
WITH_MESSAGE = Q(message__isnull=False) & ~Q(message='')


def of_owner(reviews: QuerySet, owner: StationOwner | None) -> QuerySet:
    """The reviews of the owner's stations that the public sees (none without an owner)."""
    if owner is None:
        return reviews.none()
    return reviews.filter(station__owner=owner, station__disabled=False, verified=True)


def unanswered(reviews: QuerySet) -> QuerySet:
    """The reviews with a message and no reply: what waits for the owner (star-only ratings need none)."""
    return reviews.filter(WITH_MESSAGE, station_reply='')


def unanswered_count(owner: StationOwner | None) -> int:
    return unanswered(of_owner(Reviews.objects.all(), owner)).count()


# Unopened --------------------------------------------------------------------------------------------------------

UNOPENED = WITH_MESSAGE & Q(owner_opened_at__isnull=True)
UNOPENED_CACHE_SECONDS = 10 * 60
COUNTED_FIELDS = {'message', 'verified', 'station', 'owner_opened_at'}


def unopened_key(owner_id: int) -> str:
    return f'partners:unopened-reviews:{owner_id}'


def unopened_count(owner: StationOwner | None) -> int:
    """How many of the owner's public reviews with a message it hasn't opened yet: one count, then the cache."""
    if owner is None:
        return 0
    return cache.get_or_set(unopened_key(owner.pk),
                            lambda: of_owner(Reviews.objects.all(), owner).filter(UNOPENED).count(),
                            UNOPENED_CACHE_SECONDS)


def forget_unopened(owner_id: int | None):
    if owner_id:
        cache.delete(unopened_key(owner_id))


def mark_opened(review: Reviews) -> bool:
    """The owner opened the review: the first time only (one UPDATE, none once it is set)."""
    if review.owner_opened_at is not None:
        return False
    opened = Reviews.objects.filter(pk=review.pk, owner_opened_at__isnull=True).update(owner_opened_at=timezone.now())
    if opened:
        forget_unopened(review.station.owner_id)
    return bool(opened)


def on_review_saved(sender, instance: Reviews, **kwargs):
    """A review arrived, changed (its message, verified) or went: its station's owner counts again, after the
    commit."""
    update_fields = kwargs.get('update_fields')
    if update_fields and not COUNTED_FIELDS & set(update_fields):
        return  # a reply, an email: the count doesn't change
    station_id = instance.station_id
    transaction.on_commit(lambda: forget_unopened(
        Stations.objects.filter(pk=station_id).values_list('owner_id', flat=True).first()))


# Replies ---------------------------------------------------------------------------------------------------------

def reply(review: Reviews, text: str, user) -> bool:
    """Publish or edit the reply (review_replies.ReplyRefused when it can't); the reviewer's email is queued after
    the commit. False when nothing changed."""
    with transaction.atomic():
        changed = review_replies.upsert(review, text, user)
    if changed and review.email:
        _after_commit(lambda: queue_reply_email(review.pk))
    return changed


def delete_reply(review: Reviews) -> bool:
    with transaction.atomic():
        return review_replies.delete(review)


def queue_reply_email(review_id: int):
    from ..tasks.reviews import send_reply_email

    send_reply_email.apply_async((review_id,), countdown=int(REPLY_EMAIL_DELAY.total_seconds()))


def start_of_day(moment) -> datetime:
    """Midnight in Romania of the day `moment` falls on."""
    local = moment.astimezone(ROMANIA)
    return datetime.combine(local.date(), time.min, tzinfo=ROMANIA)


def emailed_today(email: str, now) -> bool:
    """Whether the address got a reply email today (Romania's day), for any review."""
    return Reviews.objects.filter(email__iexact=email, station_reply_emailed_at__gte=start_of_day(now)).exists()


def email_reply(review_id: int) -> str:
    """The reviewer's email with the reply, if still due: 'sent', or why not. Claimed with an update first, so two
    workers never send the same reply twice."""
    from . import emails

    review = Reviews.objects.select_related('station').filter(pk=review_id).first()
    if review is None or not review.email or not review.public_reply or not review.verified:
        return 'nothing'
    last = review.station_reply_emailed_at
    if last is not None and review.station_reply_at is not None and review.station_reply_at <= last:
        return 'sent already'  # this text went out
    now = timezone.now()
    if emailed_today(review.email, now):
        return 'address emailed today'
    if not Reviews.objects.filter(pk=review.pk, station_reply_emailed_at=last).update(station_reply_emailed_at=now):
        return 'sent already'  # another worker sent it
    try:
        emails.send(emails.review_reply(review))
    except Exception:
        Reviews.objects.filter(pk=review.pk, station_reply_emailed_at=now).update(station_reply_emailed_at=last)
        raise
    return 'sent'


# The owner's email about a new review ------------------------------------------------------------------------------

def owner_account(station: Stations) -> PartnerAccount | None:
    """The login of the station's owner, once it finished its first steps."""
    if not station.owner_id or station.disabled:
        return None
    return (PartnerAccount.objects.select_related('user', 'agreement__owner')
            .filter(agreement__owner_id=station.owner_id, agreement__kind=AgreementKind.STATION,
                    onboarded_at__isnull=False, user__is_active=True).first())


def _count_today(account: PartnerAccount) -> int:
    """This email's number today (Romania's day) for the account."""
    key = f'partners:review-emails:{account.pk}:{timezone.now().astimezone(ROMANIA):%Y-%m-%d}'
    cache.add(key, 0, timeout=2 * 24 * 3600)
    return cache.incr(key)


def notify_owner(review_id: int) -> str:
    """The owner's email about a new written review: 'sent', or why not."""
    from . import emails

    review = Reviews.objects.select_related('station', 'song__artist').filter(pk=review_id).first()
    if review is None or not review.verified or not review.message:
        return 'nothing'
    account = owner_account(review.station)
    if account is None or not account.review_emails or not account.user.email:
        return 'off'
    if _count_today(account) > MAX_REVIEW_EMAILS_PER_DAY:
        return 'capped'
    emails.send(emails.new_review(review, account))
    return 'sent'


def queue_owner_email(review_id: int):
    from ..tasks.reviews import send_new_review_email

    send_new_review_email.delay(review_id)


def _after_commit(queue):
    def run():
        try:
            queue()
        except Exception as error:  # the reply is saved; the email is a convenience
            logger.error('Could not queue a review email: %s', error)

    transaction.on_commit(run)


def on_review_written(sender, review, **kwargs):
    """radio_crestin's `review_written`: the owner's email once the review is stored."""
    review_id = review.pk
    _after_commit(lambda: queue_owner_email(review_id))


def set_review_emails(account: PartnerAccount, wanted: bool):
    """"Contul meu"'s switch: an email for each new written review, or none."""
    account.review_emails = wanted
    PartnerAccount.objects.filter(pk=account.pk).update(review_emails=wanted)
