"""Brings the coming days' verses of the day from versete-biblice.ro into `DailyVerse`.

Run every morning at 7 (Romanian time) by `tasks/sync_daily_verses.py`. It takes today and the
next days, so a verse is in place before its midnight: the apps keep a verse until midnight
(`valid_until`), and one pinned to today in the morning would reach only the apps that had not
asked yet. Days the site has no verse for keep their turn among our own verses.
"""
from datetime import date, timedelta

import requests

from ..models import DailyVerse

API_URL = 'https://versete-biblice.ro/api/v1/bible/daily-verses'
TRANSLATION = 'vdcc'
DAYS_AHEAD = 7
TIMEOUT_SECONDS = 20


def fetch(start: date, end: date) -> list[dict]:
    """The site's daily verses from `start` to `end`, both included."""
    response = requests.get(API_URL, timeout=TIMEOUT_SECONDS, params={
        'bibleTranslationSlug': TRANSLATION,
        'startDate': start.isoformat(),
        'endDate': end.isoformat(),
    })
    response.raise_for_status()
    return response.json().get('dailyVerses') or []


def romanian_reference(entry: dict) -> str:
    """ "Ioan 3:16-17" from the verses' Romanian book name; the site's own reference is English."""
    verses = entry['verses']
    first, last = verses[0], verses[-1]
    if first['bookSlug'] != last['bookSlug'] or first['chapter'] != last['chapter']:
        return entry['reference']
    span = str(first['verse']) if first['verse'] == last['verse'] else f"{first['verse']}-{last['verse']}"
    return f"{first['bookName']} {first['chapter']}:{span}"


def upsert(entry: dict) -> DailyVerse | None:
    """Pins the entry's verse to its day; keeps the day's picture and its Enabled choice."""
    if not entry.get('verses'):
        return None
    verse, _ = DailyVerse.objects.update_or_create(
        date=date.fromisoformat(entry['date']),
        defaults={
            'reference': romanian_reference(entry),
            'text': ' '.join(v['text'].strip() for v in entry['verses']),
            'translation': TRANSLATION.upper(),
        },
    )
    return verse


def sync(today: date) -> list[DailyVerse]:
    entries = fetch(today, today + timedelta(days=DAYS_AHEAD))
    return [verse for verse in map(upsert, entries) if verse]
