"""Brings the verse of the day of Radio Crestin's WhatsApp groups into `DailyVerse`, word for word.

The WhatsApp sender (versetul-zilei-whatsapp, src/content.ts, `verse-feed`) posts resursecrestine.ro's
"Versetul zilei" feed every morning at 08:30; the TVs show the same verse. The feed holds one item, the
current day's, dated by its pubDate: there is no feed for another day, so nothing to fetch ahead or
back. Run every night at 01:00 Romanian time by `tasks/sync_daily_verses.py` (again every 20 minutes
until the feed shows the new day) and by `manage.py fetch_daily_verses`. Running it again updates the day.
"""
import re
import unicodedata
from dataclasses import dataclass
from datetime import date

import feedparser
import requests

from ..models import DailyVerse

FEED_URL = 'https://www.resursecrestine.ro/xml/feed/versetul-zilei'
TRANSLATION = 'Cornilescu'
TIMEOUT_SECONDS = 20
HEADERS = {'User-Agent': 'RadioCrestin/1.0 (+https://www.radiocrestin.ro)', 'Accept': 'application/rss+xml, text/xml'}

# The books of the Bible as biblia.resursecrestine.ro (Cornilescu) names them; the WhatsApp sender's list.
BIBLE_BOOKS = (
    'Geneza', 'Exodul', 'Leviticul', 'Numeri', 'Deuteronomul', 'Iosua', 'Judecătorii', 'Rut',
    '1 Samuel', '2 Samuel', '1 Împărați', '2 Împărați', '1 Cronici', '2 Cronici',
    'Ezra', 'Neemia', 'Estera', 'Iov', 'Psalmii', 'Proverbele', 'Eclesiastul', 'Cântarea cântărilor',
    'Isaia', 'Ieremia', 'Plângerile lui Ieremia', 'Ezechiel', 'Daniel', 'Osea', 'Ioel', 'Amos',
    'Obadia', 'Iona', 'Mica', 'Naum', 'Habacuc', 'Țefania', 'Hagai', 'Zaharia', 'Maleahi',
    'Matei', 'Marcu', 'Luca', 'Ioan', 'Faptele apostolilor', 'Romani', '1 Corinteni', '2 Corinteni',
    'Galateni', 'Efeseni', 'Filipeni', 'Coloseni', '1 Tesaloniceni', '2 Tesaloniceni',
    '1 Timotei', '2 Timotei', 'Tit', 'Filimon', 'Evrei', 'Iacov', '1 Petru', '2 Petru',
    '1 Ioan', '2 Ioan', '3 Ioan', 'Iuda', 'Apocalipsa',
)


def plain(name: str) -> str:
    """ "Plângerile lui  Ieremia" and "plangerile lui ieremia" name the same book."""
    without_marks = ''.join(c for c in unicodedata.normalize('NFD', name) if not unicodedata.combining(c))
    return ' '.join(without_marks.lower().split())


BOOKS = {plain(book): book for book in BIBLE_BOOKS}
BOOKS_BY_SLUG = {key.replace(' ', '-'): book for key, book in BOOKS.items()}
MAX_BOOK_WORDS = max(len(book.split()) for book in BIBLE_BOOKS)
# Longest book name first, so "1 Ioan 3:16" is not read as "Ioan 3:16".
TRAILING_REFERENCES = [
    re.compile(r'\s+((?:\S+\s+){%d}\S+)\s+(\d+):(\d+)(?:[-–](\d+))?\s*$' % (words - 1))
    for words in range(MAX_BOOK_WORDS, 0, -1)
]
VERSE_LINK = re.compile(r'biblia\.resursecrestine\.ro/([a-z0-9-]+)/(\d+)/(\d+)')


class SiteAnswerError(ValueError):
    """The feed answered something that is not a verse of the day."""


@dataclass(frozen=True)
class FeedVerse:
    date: date
    reference: str
    book: str
    chapter: int
    verse_start: int
    verse_end: int
    text: str
    translation: str
    source_url: str


def fetch() -> bytes:
    response = requests.get(FEED_URL, timeout=TIMEOUT_SECONDS, headers=HEADERS)
    response.raise_for_status()
    return response.content


def split_reference(raw: str) -> tuple[tuple[str, int, int, int] | None, str]:
    """The feed ends the verse with its reference ("...cugetă la Legea Lui!  Psalmii 1:2"). Only a real
    book name before the trailing chapter:verse counts, as in the WhatsApp sender's `splitReference`.
    Returns ((book, chapter, first verse, last verse) or None, the text without it)."""
    for pattern in TRAILING_REFERENCES:
        match = pattern.search(raw)
        if match and match.start() > 0 and plain(match.group(1)) in BOOKS:
            book = ' '.join(match.group(1).split())
            chapter, first = int(match.group(2)), int(match.group(3))
            return (book, chapter, first, int(match.group(4) or first)), raw[:match.start()].strip()
    return None, raw.strip()


def reference_from_link(link: str) -> tuple[str, int, int, int] | None:
    """ "https://biblia.resursecrestine.ro/filipeni/1/21#versetul-21": Filipeni 1:21."""
    match = VERSE_LINK.search(link or '')
    book = match and BOOKS_BY_SLUG.get(match.group(1))
    if not book:
        return None
    verse = int(match.group(3))
    return book, int(match.group(2)), verse, verse


def parse(feed: bytes, today: date) -> FeedVerse:
    """The feed's verse, dated by its pubDate (`today` only if it has none, as the WhatsApp sender assumes)."""
    entries = feedparser.parse(feed).entries
    raw = entries[0].get('title', '') if entries else ''
    if not raw.strip():
        raise SiteAnswerError(f'resursecrestine.ro answered without a verse: {feed[:200]!r}')
    entry = entries[0]
    found, text = split_reference(raw)
    found = found or reference_from_link(entry.get('link'))
    if not found:
        raise SiteAnswerError(f'No reference in the verse of the day: {raw!r}')
    book, chapter, first, last = found
    span = f'{first}' if first == last else f'{first}-{last}'
    published = entry.get('published_parsed')
    return FeedVerse(
        date=date(*published[:3]) if published else today,
        reference=f'{book} {chapter}:{span}',
        book=book, chapter=chapter, verse_start=first, verse_end=last,
        text=text,
        translation=TRANSLATION,
        source_url=entry.get('link') or FEED_URL,
    )


def upsert(verse: FeedVerse) -> DailyVerse:
    """Pins the feed's verse to its day; keeps the day's picture and its Enabled choice."""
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


def sync(today: date) -> DailyVerse:
    """Fetches the feed's current verse and stores it under its own day (which may still be yesterday)."""
    return upsert(parse(fetch(), today))
