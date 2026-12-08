"""The verse of the day ("Versetul zilei"), as /api/v1/daily-verse/ serves it.

The day is the calendar day in Romania: the verse changes at midnight Europe/Bucharest,
the same moment for every app. A day without its own verse shows yesterday's, then one of ours.
"""
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from ..models import DailyVerse
from .picture_copies import shown_url

ROMANIA = ZoneInfo('Europe/Bucharest')
# The day's own verse comes at 01:00 (`tasks/sync_daily_verses.py`): until then, a stand-in.
STAND_IN_SECONDS = 15 * 60


def day_in_romania(now: datetime) -> date:
    return now.astimezone(ROMANIA).date()


def next_midnight(day: date) -> datetime:
    """The midnight that ends `day` in Romania (DST changes happen at 3-4 am, never at midnight)."""
    return datetime.combine(day + timedelta(days=1), time.min, tzinfo=ROMANIA)


def seconds_between(start: datetime, end: datetime) -> float:
    # In UTC: two times in the same zone subtract by the clock, a 23-hour day would count 24.
    return (end.astimezone(timezone.utc) - start.astimezone(timezone.utc)).total_seconds()


def seconds_until_next_verse(now: datetime) -> float:
    return seconds_between(now, next_midnight(day_in_romania(now)))


def verse_for(day: date) -> DailyVerse | None:
    """The enabled verse pinned to `day`; if the feed had none for it yet (or was down), yesterday's;
    else one of the enabled verses without a date.

    The pick depends only on the day and on which verses exist, so every app sees the same one.
    """
    enabled = DailyVerse.objects.filter(enabled=True)
    pinned = enabled.filter(date__in=[day, day - timedelta(days=1)]).order_by('-date').first()
    if pinned:
        return pinned
    pool = enabled.filter(date__isnull=True).order_by('id')
    count = pool.count()
    if not count:
        return None
    return pool[day.toordinal() % count]


def valid_until(now: datetime, day: date, verse: DailyVerse | None) -> datetime:
    """The next midnight for the day's own verse. A stand-in only for 15 minutes, so the apps that asked
    before the night's fetch get the day's verse soon after it, not at the next midnight."""
    midnight = next_midnight(day)
    if verse is not None and verse.date == day:
        return midnight
    soon = (now + timedelta(seconds=STAND_IN_SECONDS)).astimezone(ROMANIA).replace(microsecond=0)
    return min(midnight, soon)


def answer(now: datetime) -> tuple[dict, datetime]:
    """The API's answer, and the moment it stops being valid."""
    day = day_in_romania(now)
    verse = verse_for(day)
    until = valid_until(now, day, verse)
    return {
        'verse': verse and {
            'reference': verse.reference,
            'text': verse.text,
            'translation': verse.translation,
            'image_url': shown_url(verse.image_url, verse.image_copy_url) or None,
            'date': day.isoformat(),
        },
        'valid_until': until.isoformat(),
    }, until
