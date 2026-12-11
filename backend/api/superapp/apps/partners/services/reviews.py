"""A station owner's reviews in the portal: the reviews of its stations that the public sees (verified), its public
replies, and the emails they cause.

- The reviewer gets the reply by email when it is published or edited, only if they left an address, at most once
  every 10 minutes: an edit sooner waits for the 10 minutes and goes out then, with the latest text.
- The owner's login gets an email for each new review with a message on its stations (radio_crestin's
  `review_written` signal), unless turned off in "Contul meu", and at most 20 a day: past that, the portal shows them.
"""
import logging
import math
from dataclasses import dataclass
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone

from superapp.apps.radio_crestin.models import Agreement, AgreementKind, Reviews, Songs, Stations
from superapp.apps.radio_crestin.services import agreements as rc, review_replies

from ..models import PartnerAccount

logger = logging.getLogger(__name__)

PER_PAGE = 20
REPLY_EMAIL_INTERVAL = timedelta(minutes=10)
MAX_REVIEW_EMAILS_PER_DAY = 20
ROMANIA = ZoneInfo('Europe/Bucharest')
WITH_MESSAGE = Q(message__isnull=False) & ~Q(message='')


@dataclass(frozen=True)
class Filters:
    """What the reviews page shows: one station, one song, only the written ones still waiting for a reply."""

    station: Stations | None = None
    song: Songs | None = None
    unanswered: bool = False


def shown(agreement: Agreement) -> QuerySet:
    """The reviews of the owner's stations that the public sees, newest first."""
    station_ids = [station.pk for station in rc.stations_of(agreement)]
    return (Reviews.objects.filter(station_id__in=station_ids, verified=True)
            .select_related('station', 'song__artist').order_by('-created_at', '-pk'))


def unanswered(reviews: QuerySet) -> QuerySet:
    """The reviews with a message and no reply: what waits for the owner (star-only ratings need none)."""
    return reviews.filter(WITH_MESSAGE, station_reply='')


def unanswered_count(agreement: Agreement) -> int:
    if agreement.kind != AgreementKind.STATION or not agreement.owner_id:
        return 0
    return unanswered(shown(agreement)).count()


def listing(agreement: Agreement, filters: Filters) -> QuerySet:
    reviews = shown(agreement)
    if filters.station is not None:
        reviews = reviews.filter(station=filters.station)
    if filters.song is not None:
        reviews = reviews.filter(song=filters.song)
    return unanswered(reviews) if filters.unanswered else reviews


def review_of(agreement: Agreement, pk: int) -> Reviews | None:
    """One review the owner may answer (None: not one of its stations' public reviews)."""
    return shown(agreement).filter(pk=pk).first()


# Replies ---------------------------------------------------------------------------------------------------------

def reply(review: Reviews, text: str, user) -> bool:
    """Publish or edit the reply (review_replies.ReplyRefused when it can't); the reviewer's email goes out after
    the commit. False when nothing changed."""
    with transaction.atomic():
        changed = review_replies.upsert(review, text, user)
    if changed and review.email:
        _after_commit(lambda: queue_reply_email(review.pk, review.station_reply_emailed_at))
    return changed


def delete_reply(review: Reviews) -> bool:
    with transaction.atomic():
        return review_replies.delete(review)


def reply_email_delay(last_emailed_at, now=None) -> int:
    """Seconds until the reviewer may get the next email (0: now)."""
    if last_emailed_at is None:
        return 0
    wait = (last_emailed_at + REPLY_EMAIL_INTERVAL - (now or timezone.now())).total_seconds()
    return math.ceil(wait) if wait > 0 else 0


def queue_reply_email(review_id: int, last_emailed_at):
    from ..tasks.reviews import send_reply_email

    send_reply_email.apply_async((review_id,), countdown=reply_email_delay(last_emailed_at))


def email_reply(review_id: int) -> tuple[str, int]:
    """The reviewer's email with the reply, if it is still due: ('sent' | 'later' | 'nothing', seconds to wait).
    Claimed with an update first, so two workers never send the same reply twice."""
    from . import emails

    review = Reviews.objects.select_related('station', 'song__artist').filter(pk=review_id).first()
    if review is None or not review.email or not review.public_reply or not review.verified:
        return 'nothing', 0
    last = review.station_reply_emailed_at
    if last is not None and review.station_reply_at is not None and review.station_reply_at <= last:
        return 'nothing', 0  # this text went out already
    now = timezone.now()
    wait = reply_email_delay(last, now)
    if wait:
        return 'later', wait
    if not Reviews.objects.filter(pk=review.pk, station_reply_emailed_at=last).update(station_reply_emailed_at=now):
        return 'nothing', 0  # another worker sent it
    try:
        emails.send(emails.review_reply(review))
    except Exception:
        Reviews.objects.filter(pk=review.pk, station_reply_emailed_at=now).update(station_reply_emailed_at=last)
        raise
    return 'sent', 0


# The owner's email about a new review ------------------------------------------------------------------------------

def owner_account(station: Stations) -> PartnerAccount | None:
    """The login of the station's owner, once it finished its first steps."""
    if not station.owner_id or station.disabled:
        return None
    return (PartnerAccount.objects.select_related('user', 'agreement__owner')
            .filter(agreement__owner_id=station.owner_id, agreement__kind=AgreementKind.STATION,
                    onboarded_at__isnull=False).first())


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
