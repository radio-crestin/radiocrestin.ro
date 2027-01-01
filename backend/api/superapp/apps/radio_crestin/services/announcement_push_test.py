"""The A/B test of an announcement's notification: who gets which variant, and the winner for everyone else.

How the leading push tools do it (backend/docs/push-ab-tests.md): a share of the matching phones, picked at random, is
split evenly between the variants and all are sent at once; a few hours later the variant with the best open rate goes
to the phones left out. Variant A is the notification itself.

Each phone is a row (AnnouncementPushRecipient) before anything is sent, marked just before its batch goes out: a
worker that stops halfway leaves phones without the notification, which the next run sends to, and none gets it twice.
An open is the apps' own `push_opened` event, matched to the phone's row (record_opens), so every app version in the
stores can be tested.
"""
import logging
import math
import random
from dataclasses import asdict, replace
from datetime import datetime, timedelta
from typing import Optional

from django.db import transaction
from django.db.models import Count, F, Q
from django.utils import timezone

from ..models import (
    Announcement, AnnouncementPushRecipient, AnnouncementPushTest, AnnouncementPushVariant, PushWinner,
)
from ..models.announcement_events import RETENTION_DAYS
from ..models.announcement_push_tests import ORIGINAL
from . import announcement_push
from .announcement_push import BATCH_SIZE, Content, Device
from .listening_days import DAY_TIME_ZONE

logger = logging.getLogger(__name__)

# The winner never goes out by itself between these hours (Romania's time): it waits for the morning.
QUIET_FROM, QUIET_TO = 22, 8
# An automatic winner that couldn't go out (the announcement was hidden) is dropped after this long, not sent later.
WINNER_EXPIRES = timedelta(days=1)
# A send without an end after this long is handed to a worker again, until it is GOES_ON_FOR old.
STUCK_AFTER = timedelta(minutes=15)
GOES_ON_FOR = timedelta(days=1)
# After this long the phones of a test are forgotten, so the rest can't be told from them any more.
KEPT = timedelta(days=RETENTION_DAYS)
SURE = 0.05  # a difference is clear when chance alone gives it less often than this (95% confidence)


# ---------------------------------------------------------------- variants

def other_variants(announcement: Announcement) -> list:
    """The variants besides A, in their order."""
    return [variant for variant in announcement.push_variants.all() if variant.letter != ORIGINAL]


def is_on(announcement: Announcement) -> bool:
    return announcement.push_ab_test and bool(other_variants(announcement))


def test_of(announcement: Announcement) -> Optional[AnnouncementPushTest]:
    """The announcement's test once it was sent, or None."""
    return AnnouncementPushTest.objects.select_related('winner').filter(announcement=announcement).first()


def variant_content(original: Content, variant: AnnouncementPushVariant) -> Content:
    """A variant's notification: what it leaves empty is variant A's."""
    own = {'title': variant.title, 'body': variant.body, 'subtitle': variant.subtitle.strip(), 'color': variant.color,
           'image': announcement_push.image_url(variant.image)}
    content = replace(original, **{name: value for name, value in own.items() if value})
    return replace(content, image='') if variant.no_image else content


def contents(announcement: Announcement) -> dict:
    """What each variant shows, by letter, A first, before the test is sent."""
    original = announcement_push.content_of(announcement)
    return {ORIGINAL: original, **{
        variant.letter: variant_content(original, variant) for variant in other_variants(announcement)}}


def name_variants(announcement: Announcement):
    """Letters B, C, … in the order they were added, without gaps; nothing once the test was sent."""
    if AnnouncementPushTest.objects.filter(announcement=announcement).exists():
        return
    variants = announcement.push_variants.exclude(letter=ORIGINAL).order_by('id')
    for index, variant in enumerate(variants, start=1):
        letter = chr(ord(ORIGINAL) + index)
        if variant.letter != letter:
            AnnouncementPushVariant.objects.filter(pk=variant.pk).update(letter=letter)


# ---------------------------------------------------------------- the split

def test_size(phones: int, percent: int, groups: int) -> int:
    """How many phones get the test: the percent, at least one per variant, at most all."""
    return min(phones, max(groups, round(phones * percent / 100)))


def split(phones, percent: int, groups: int, shuffle=random.shuffle) -> list:
    """Picks the test's phones at random and deals them to `groups` lists.

    Each platform is in the test, and in every variant, in the share it has of all the phones (Android's and iPhone's
    open rates differ, so an uneven deal would favor a variant); the lists differ by one phone at most.
    """
    phones = list(phones)
    shuffle(phones)
    phones.sort(key=lambda phone: phone.platform)  # stable: still random within each platform
    size = test_size(len(phones), percent, groups)
    picked = [phones[index * len(phones) // size] for index in range(size)]
    dealt = [picked[group::groups] for group in range(groups)]
    shuffle(dealt)  # or the odd phone left over would always be variant A's
    return dealt


# ---------------------------------------------------------------- sending

def run(announcement: Announcement) -> dict:
    """Sends the test: fixes what each variant shows and which phones get it, then sends. Run again (a worker
    stopped), it goes on with the phones left."""
    _require_configured()
    test = test_of(announcement) or _start(announcement)
    if test is None:  # fewer phones than variants: nothing to compare, nothing sent
        Announcement.objects.filter(pk=announcement.pk).update(push_sent_at=timezone.now(), push_sent_count=0)
        logger.warning('Announcement %s: too few phones for its A/B test, nothing sent', announcement.slug)
        return {'sent': 0}
    if test.sent_at is None:
        _send_unsent(test)
    return {'sent': test.recipients.filter(in_rest=False, sent_at__isnull=False, failed=False).count()}


def _require_configured():
    if not announcement_push.is_configured():
        raise RuntimeError(f'Push is not configured: {announcement_push.CREDENTIALS_ENV} is missing.')


@transaction.atomic
def _start(announcement: Announcement) -> Optional[AnnouncementPushTest]:
    # One at a time: a second click waits here, then finds the test.
    announcement = Announcement.objects.select_for_update().get(pk=announcement.pk)
    test = test_of(announcement)
    if test is not None:
        return test
    name_variants(announcement)
    shown = contents(announcement)
    phones = announcement_push.unique_phones(_phones(announcement))
    if len(phones) < len(shown):
        return None
    now = timezone.now()
    test = AnnouncementPushTest.objects.create(
        announcement=announcement, percent=announcement.push_ab_percent, queued_at=now)
    for (letter, content), group in zip(shown.items(), split(phones, test.percent, len(shown))):
        variant, _created = AnnouncementPushVariant.objects.update_or_create(
            announcement=announcement, letter=letter, defaults={'content': asdict(content)})
        _add_recipients(test, variant, group)
    Announcement.objects.filter(pk=announcement.pk).update(push_sent_at=now, push_sent_count=0)
    return test


def _phones(announcement: Announcement):
    """The matching phones, each with its device id: what an open is matched by."""
    for device in announcement_push.matching_devices(announcement):
        if device.device_id:
            yield device


def _add_recipients(test, variant, phones, in_rest=False):
    AnnouncementPushRecipient.objects.bulk_create([
        AnnouncementPushRecipient(test=test, variant=variant, in_rest=in_rest, device_id=phone.device_id,
                                  platform=phone.platform, token=phone.token)
        for phone in phones
    ], batch_size=2000, ignore_conflicts=in_rest)


def _send_unsent(test: AnnouncementPushTest):
    """Sends to every phone of the test not sent to yet, a batch of each variant in turn, so all go out together."""
    app = announcement_push._firebase_app()
    announcement = Announcement.objects.select_related('category').get(pk=test.announcement_id)
    in_rest = test.sent_at is not None
    waiting = list(AnnouncementPushVariant.objects.filter(
        announcement=announcement, pk__in=test.recipients.filter(sent_at__isnull=True).values('variant')))
    while waiting:
        waiting = [variant for variant in waiting if _send_next(test, announcement, variant, in_rest, app)]
    _finish(test, announcement, in_rest)


def _send_next(test, announcement, variant, in_rest, app) -> bool:
    """One batch of a variant's phones; False when none is left."""
    announcement_push.sign_in(app)  # refused, or no network: it stops here, before this batch is marked
    with transaction.atomic():
        unsent = test.recipients.filter(variant=variant, sent_at__isnull=True)
        batch = {row.token: row for row in unsent.select_for_update(skip_locked=True).order_by('id')[:BATCH_SIZE]}
        rows = AnnouncementPushRecipient.objects.filter(pk__in=[row.pk for row in batch.values()])
        rows.update(sent_at=timezone.now())
    if not batch:
        return False
    devices = [Device(id=row.pk, platform=row.platform, token=row.token) for row in batch.values()]
    try:
        result = announcement_push.send_batch(announcement, Content(**variant.content), devices, app)
    except Exception:
        # Firebase sends a batch's messages side by side and raises for all of them when one breaks: the others may
        # have arrived. So these phones are never sent to again, and aren't counted.
        rows.update(failed=True)
        raise
    if result.failed:
        AnnouncementPushRecipient.objects.filter(pk__in=[device.id for device in result.failed]).update(failed=True)
    sent = len(result.sent)
    if in_rest:
        AnnouncementPushTest.objects.filter(pk=test.pk).update(rest_sent_count=F('rest_sent_count') + sent)
    else:
        AnnouncementPushVariant.objects.filter(pk=variant.pk).update(sent_count=F('sent_count') + sent)
    Announcement.objects.filter(pk=announcement.pk).update(push_sent_count=F('push_sent_count') + sent)
    return True


def _finish(test, announcement, in_rest):
    """Stamps the end of this send, once, and reports it per variant."""
    now = timezone.now()
    field = 'rest_sent_at' if in_rest else 'sent_at'
    ended = AnnouncementPushTest.objects.filter(pk=test.pk, **{f'{field}__isnull': True}).update(**{field: now})
    if not ended:
        return
    setattr(test, field, now)
    Announcement.objects.filter(pk=announcement.pk).update(push_sent_at=now)
    delivered = Q(failed=False)
    rows = (test.recipients.filter(in_rest=in_rest).order_by().values('variant__letter')
            .annotate(sent=Count('pk', filter=delivered), failed_count=Count('pk', filter=~delivered),
                      android=Count('pk', filter=delivered & Q(platform='android')),
                      ios=Count('pk', filter=delivered & Q(platform='ios'))))
    for row in rows:
        result = {'sent': row['sent'], 'android': row['android'], 'ios': row['ios'], 'failed': row['failed_count'],
                  'cleared_tokens': 0}
        announcement_push.capture_sent(
            announcement, result, ab_variant=row['variant__letter'], ab_phase='winner' if in_rest else 'test')
        logger.info('Announcement %s A/B test, variant %s%s sent: %s', announcement.slug, row['variant__letter'],
                    ' (winner)' if in_rest else '', result)


# ---------------------------------------------------------------- results

def record_opens(announcement_ids, device_id: str):
    """Counts a phone's open for the variant it got: once per phone, only after it was sent."""
    if not device_id or not announcement_ids:
        return
    rows = AnnouncementPushRecipient.objects.filter(
        test__announcement_id__in=announcement_ids, device_id=device_id, sent_at__isnull=False, failed=False,
        opened_at__isnull=True)
    for row in rows:
        if not AnnouncementPushRecipient.objects.filter(pk=row.pk, opened_at__isnull=True).update(
                opened_at=timezone.now()):
            continue  # the same open, reported twice at once
        if row.in_rest:
            AnnouncementPushTest.objects.filter(pk=row.test_id).update(rest_open_count=F('rest_open_count') + 1)
        else:
            AnnouncementPushVariant.objects.filter(pk=row.variant_id).update(open_count=F('open_count') + 1)


def best(variants):
    """The variant with the best open rate; the first of equals, so A when nobody opened any."""
    return max(variants, key=lambda variant: (variant.open_rate or 0, -ord(variant.letter)))


def chance(one, other) -> float:
    """How likely chance alone gives two variants open rates this far apart (a two-proportion z-test, the same as the
    chi-squared test the push tools use); 1 while there are too few opens to tell."""
    phones = one.sent_count + other.sent_count
    if not one.sent_count or not other.sent_count:
        return 1.0
    rate = (one.open_count + other.open_count) / phones
    smaller = min(one.sent_count, other.sent_count)
    if smaller * min(rate, 1 - rate) < 5:
        return 1.0
    error = math.sqrt(rate * (1 - rate) * (1 / one.sent_count + 1 / other.sent_count))
    return math.erfc(abs(one.open_rate - other.open_rate) / error / math.sqrt(2))


def is_clear(variants) -> bool:
    """Whether the best variant beats every other one with 95% confidence. Each of several comparisons must pass a
    stricter bar (Bonferroni), or with ten variants one would often look better by chance."""
    leader = best(variants)
    others = [variant for variant in variants if variant.pk != leader.pk]
    return all(chance(leader, other) < SURE / len(others) for other in others)


# ---------------------------------------------------------------- the winner

def by_day(moment: datetime) -> datetime:
    """`moment`, or the next morning when it is at night."""
    moment = moment.astimezone(DAY_TIME_ZONE)
    if QUIET_TO <= moment.hour < QUIET_FROM:
        return moment
    if moment.hour >= QUIET_FROM:
        moment += timedelta(days=1)
    return moment.replace(hour=QUIET_TO, minute=0, second=0, microsecond=0)


def winner_due_at(sent_at: datetime, hours: int) -> datetime:
    """When the winner goes out by itself: the hours after the test, never at night."""
    return by_day(sent_at + timedelta(hours=hours))


def winner_goes_at(test: AnnouncementPushTest, now: datetime) -> Optional[datetime]:
    """When the winner goes out by itself, seen from `now`: an overdue one at once, or in the morning; None when that
    is too late. Whether the announcement shows then is the caller's to ask."""
    due = winner_due_at(test.sent_at, test.announcement.push_ab_hours)
    goes_at = by_day(max(due, now))
    return goes_at if goes_at < due + WINNER_EXPIRES else None


def can_go_on(test: AnnouncementPushTest, now: datetime) -> bool:
    """Whether a send that stopped halfway still goes on by itself: while the announcement shows, for a day."""
    return test.announcement.is_live(now) and now - (test.decided_at or test.created_at) < GOES_ON_FOR


def can_pick(test: AnnouncementPushTest, now: Optional[datetime] = None) -> bool:
    """Whether the rest still waits for a winner."""
    now = now or timezone.now()
    return bool(test.sent_at) and test.has_rest and not test.decided_at and test.created_at > now - KEPT


def pick(test: AnnouncementPushTest, variant: AnnouncementPushVariant, by_staff: bool) -> bool:
    """Makes `variant` the winner and hands its send to a worker; False when one was picked already."""
    from ..tasks.send_announcement_push import send_announcement_push_winner

    now = timezone.now()
    if not can_pick(test, now):
        return False
    picked = AnnouncementPushTest.objects.filter(pk=test.pk, decided_at__isnull=True).update(
        winner=variant, decided_at=now, decided_by_staff=by_staff, queued_at=now)
    if picked:
        transaction.on_commit(lambda: send_announcement_push_winner.delay(test.pk))
    return bool(picked)


def send_winner(test: AnnouncementPushTest) -> dict:
    """Sends the winner to the matching phones that weren't in the test. Who matches is asked again now, as the push
    tools do: new phones are in, phones that turned notifications off are out."""
    _require_configured()
    if test.winner is None or test.rest_sent_at is not None:
        return {'sent': 0}
    tested = dict(test.recipients.values_list('device_id', 'token'))
    tokens = set(tested.values())
    rest = [phone for phone in announcement_push.unique_phones(_phones(test.announcement))
            if phone.device_id not in tested and phone.token not in tokens]
    _add_recipients(test, test.winner, rest, in_rest=True)
    _send_unsent(test)
    return {'sent': AnnouncementPushTest.objects.values_list('rest_sent_count', flat=True).get(pk=test.pk)}


def advance(now: Optional[datetime] = None) -> dict:
    """Every minute: picks the winners that are due, and hands a send that stopped halfway to a worker again."""
    from ..tasks.send_announcement_push import send_announcement_push, send_announcement_push_winner

    now = now or timezone.now()
    picked = resumed = 0
    tests = (AnnouncementPushTest.objects.filter(rest_sent_at__isnull=True)
             .filter(Q(sent_at__isnull=True) | Q(percent__lt=100)).select_related('announcement'))
    for test in tests:
        if test.sent_at is None or test.decided_at is not None:
            at_night = test.decided_at is not None and not test.decided_by_staff and by_day(now) != now
            if at_night or not can_go_on(test, now):
                continue
            stuck = AnnouncementPushTest.objects.filter(pk=test.pk, queued_at__lt=now - STUCK_AFTER)
            if stuck.update(queued_at=now):
                if test.sent_at is None:
                    send_announcement_push.delay(test.announcement_id)
                else:
                    send_announcement_push_winner.delay(test.pk)
                resumed += 1
        elif _is_due(test, now):
            variants = list(AnnouncementPushVariant.objects.filter(announcement=test.announcement_id))
            picked += pick(test, best(variants), by_staff=False)
    return {'picked': picked, 'resumed': resumed}


def _is_due(test: AnnouncementPushTest, now: datetime) -> bool:
    announcement = test.announcement
    if announcement.push_ab_winner != PushWinner.AUTO or not announcement.is_live(now):
        return False
    return winner_goes_at(test, now) == now
