"""Brings versete-biblice.ro's verses of the day into `DailyVerse`, as the site gives them.

Each day keeps the site's reference (with the Romanian book name the site gives), its text letter for
letter and its translation (VDCC). Run every night at 01:00 Romanian time by `tasks/sync_daily_verses.py`
and by `manage.py fetch_daily_verses`. A run takes today and the next days, so a day's verse is in place
before its midnight: the apps keep a verse until midnight (`valid_until`). Running it again updates the
same days. Days the site has no verse for get the fallback of `services/daily_verse.py`.
"""
from dataclasses import dataclass
from datetime import date, timedelta
from urllib.parse import urlencode

import requests

from ..models import DailyVerse

SITE = 'https://versete-biblice.ro'
RANGE_URL = f'{SITE}/api/v1/bible/daily-verses'
DAY_URL = f'{SITE}/api/v1/bible/daily-verse'
TRANSLATION = 'vdcc'
DAYS_AHEAD = 7
TIMEOUT_SECONDS = 20
# The site's Cloudflare turns some generic clients away (Python-urllib gets a 403).
HEADERS = {'User-Agent': 'RadioCrestin/1.0 (+https://www.radiocrestin.ro)', 'Accept': 'application/json'}


class SiteAnswerError(ValueError):
    """The site answered something that is not a list of verses of the day."""


@dataclass(frozen=True)
class SiteVerse:
    date: date
    reference: str
    book: str
    chapter: int
    verse_start: int
    verse_end: int | None
    text: str
    translation: str
    source_url: str


def fetch(first_day: date, last_day: date) -> dict:
    """The site's answer for its verses of the day from `first_day` to `last_day`, both included."""
    response = requests.get(RANGE_URL, timeout=TIMEOUT_SECONDS, headers=HEADERS, params={
        'bibleTranslationSlug': TRANSLATION,
        'startDate': first_day.isoformat(),
        'endDate': last_day.isoformat(),
    })
    response.raise_for_status()
    return response.json()


def day_url(day: date) -> str:
    """The site's own address of one day's verse."""
    return f"{DAY_URL}?{urlencode({'bibleTranslationSlug': TRANSLATION, 'date': day.isoformat()})}"


def reference(verses: list[dict]) -> str:
    """The site's reference (its generateReference), with the Romanian book names it gives:
    "Ioan 3:16", "Ioan 3:16-17", "Romani 7:25 - 8:1", "Rut 4:22 - 1 Samuel 1:1"."""
    first, last = verses[0], verses[-1]
    start = f"{first['bookName']} {first['chapter']}:{first['verse']}"
    if first['bookSlug'] != last['bookSlug']:
        return f"{start} - {last['bookName']} {last['chapter']}:{last['verse']}"
    if first['chapter'] != last['chapter']:
        return f"{start} - {last['chapter']}:{last['verse']}"
    if first['verse'] != last['verse']:
        return f"{start}-{last['verse']}"
    return start


def parse_entry(entry: dict) -> SiteVerse | None:
    """One day of the site's answer; None when the site has no text for it in our translation."""
    try:
        day = date.fromisoformat(entry['date'])
        verses = entry['verses']
        if not verses:
            return None
        first, last = verses[0], verses[-1]
        in_one_chapter = (first['bookSlug'], first['chapter']) == (last['bookSlug'], last['chapter'])
        return SiteVerse(
            date=day,
            reference=reference(verses),
            book=first['bookName'],
            chapter=int(first['chapter']),
            verse_start=int(first['verse']),
            verse_end=int(last['verse']) if in_one_chapter else None,
            text=' '.join(verse['text'].strip() for verse in verses),
            translation=TRANSLATION.upper(),
            source_url=day_url(day),
        )
    except (KeyError, TypeError, ValueError, IndexError) as error:
        raise SiteAnswerError(f'Unexpected daily verse from versete-biblice.ro: {entry!r}') from error


def parse(answer: dict) -> list[SiteVerse]:
    """The verses of the day in the site's `daily-verses` answer."""
    if not isinstance(answer, dict) or answer.get('success') is not True:
        raise SiteAnswerError(f'versete-biblice.ro did not answer with verses: {answer!r}'[:500])
    entries = answer.get('dailyVerses')
    if not isinstance(entries, list):
        raise SiteAnswerError('versete-biblice.ro answered without a list of daily verses')
    return [verse for verse in map(parse_entry, entries) if verse]


def upsert(verse: SiteVerse) -> DailyVerse:
    """Pins the site's verse to its day; keeps the day's picture and its Enabled choice."""
    row, _ = DailyVerse.objects.update_or_create(date=verse.date, defaults={
        'reference': verse.reference,
        'book': verse.book,
        'chapter': verse.chapter,
        'verse_start': verse.verse_start,
        'verse_end': verse.verse_end,
        'text': verse.text,
        'translation': verse.translation,
        'source_url': verse.source_url,
    })
    return row


def sync(first_day: date, last_day: date | None = None) -> list[DailyVerse]:
    """Fetches and stores the site's verses from `first_day` to `last_day` (default: a week ahead)."""
    last_day = last_day or first_day + timedelta(days=DAYS_AHEAD)
    return [upsert(verse) for verse in parse(fetch(first_day, last_day))]
