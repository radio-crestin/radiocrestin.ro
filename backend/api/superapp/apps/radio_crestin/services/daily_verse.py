"""The verse of the day ("Versetul zilei"), as /api/v1/daily-verse/ serves it.

The day is the calendar day in Romania: the verse changes at midnight Europe/Bucharest,
the same moment for every app. A day without its own verse shows yesterday's, then one of ours.
"""
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from ..models import DailyVerse
from .picture_copies import shown_url

ROMANIA = ZoneInfo('Europe/Bucharest')


def day_in_romania(now: datetime) -> date:
    return now.astimezone(ROMANIA).date()


def next_midnight(day: date) -> datetime:
    """The midnight that ends `day` in Romania (DST changes happen at 3-4 am, never at midnight)."""
    return datetime.combine(day + timedelta(days=1), time.min, tzinfo=ROMANIA)


def seconds_until_next_verse(now: datetime) -> float:
    # In UTC: two times in the same zone subtract by the clock, a 23-hour day would count 24.
    midnight = next_midnight(day_in_romania(now)).astimezone(timezone.utc)
    return (midnight - now.astimezone(timezone.utc)).total_seconds()


def verse_for(day: date) -> DailyVerse | None:
    """The enabled verse pinned to `day`; if versete-biblice.ro had none for it (or was down), yesterday's;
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


def payload(now: datetime) -> dict:
    day = day_in_romania(now)
    verse = verse_for(day)
    return {
        'verse': verse and {
            'reference': verse.reference,
            'text': verse.text,
            'translation': verse.translation,
            'image_url': shown_url(verse.image_url, verse.image_copy_url) or None,
            'date': day.isoformat(),
        },
        'valid_until': next_midnight(day).isoformat(),
    }
