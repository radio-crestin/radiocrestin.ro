"""Fills in the lyrics of songs that have none from LRCLIB (https://lrclib.net), free.

Not scheduled since 2026-12-12, and what it stores is never shown: LRCLIB's lyrics often belong to
another recording than the one played (services/song_lyrics_versions.py). `fill_in_lyrics` still runs
it by hand. A database whose beat still lists `fill-in-song-lyrics` keeps running it until that
periodic task is disabled in the admin (production's is).

Run by `tasks/fill_in_song_lyrics.py` and the `fill_in_lyrics` command, never while an app waits:
the apps read what is stored. Every song with an artist is looked up once (`lyrics_checked_at`):
the ones played in the last day first, then the rest of the catalogue, newest first, so a new song
is looked up within minutes and the catalogue's backlog clears in the background. A song played
lately that LRCLIB does not know is asked again after `RECHECK_AFTER`, as LRCLIB keeps adding songs.
A failed request (no network, LRCLIB down, the egress proxy, a refused key, its rate limit) ends
the run and leaves the song unchecked, to be tried on the next run. Lyrics typed in the admin are
never replaced, and songs marked as needing none (`lyrics_not_needed`) are never asked about.

This does what LRCLIB's own bulk client, LRCGET, does for a music folder, for our song table: one
`/api/get` by title and artist per song (LRCLIB matches them ignoring case and diacritics). Its
database dump (~60 GiB compressed) would cost far more than the ~220,000 requests of a backfill.

We are a registered server-side application (env LRCLIB_APP_ID and LRCLIB_API_KEY, from LRCLIB's
developer portal): LRCLIB then allows ~6,000 requests a minute app-wide instead of ~90 per IP. We
send a few at a time (`WORKERS`), each followed by `PAUSE_SECONDS`: ~11 a second. Without the key
the lookups still work, anonymously, and should run with one worker.
"""
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Optional

import requests
from django.db.models import F, Q
from django.utils import timezone

from ..models import LyricsSource, Songs, StationsNowPlayingHistory
from . import song_lyrics_versions

logger = logging.getLogger(__name__)

API_URL = 'https://lrclib.net/api/get'
TIMEOUT_SECONDS = 10
RECHECK_AFTER = timedelta(days=30)
# Each worker waits this long after each request, so LRCLIB sees a steady pace, not bursts.
PAUSE_SECONDS = 0.3
# Requests in flight at once: ~11 a second, under a tenth of what our application may send.
WORKERS = 6
# Songs fetched from the database at a time.
BATCH_SIZE = 300
# Songs played this recently are looked up first, and again after RECHECK_AFTER.
RECENT_PLAYS = timedelta(days=1)
# LRCLIB asks every client to name itself.
USER_AGENT = 'RadioCrestin (https://www.radiocrestin.ro)'
APP_ID_ENV = 'LRCLIB_APP_ID'
API_KEY_ENV = 'LRCLIB_API_KEY'


def request_headers() -> dict:
    """Our name, plus our registered application's id and secret key when they are set."""
    headers = {'User-Agent': USER_AGENT}
    if app_id := os.environ.get(APP_ID_ENV, '').strip():
        headers['Lrclib-App-Id'] = app_id
    if api_key := os.environ.get(API_KEY_ENV, '').strip():
        headers['Lrclib-Api-Key'] = api_key
    return headers


def fetch(track_name: str, artist_name: str, session: requests.Session) -> Optional[dict]:
    """LRCLIB's record of the song, `{}` when it has none, None when it could not be asked.
    The `session` keeps its connection open from one song to the next."""
    try:
        response = session.get(
            API_URL, timeout=TIMEOUT_SECONDS, headers=request_headers(),
            params={'track_name': track_name, 'artist_name': artist_name},
        )
    except requests.RequestException as error:
        logger.info('LRCLIB unreachable: %s', error)
        return None
    if response.status_code == 404:
        return {}
    if response.status_code == 401:
        logger.error('LRCLIB refused our application (%s): check %s and %s',
                     response.text[:200], APP_ID_ENV, API_KEY_ENV)
        return None
    if response.status_code == 429:
        # Ends the run: the next starts 10 minutes later, normally well past the wait LRCLIB asks for.
        logger.warning('LRCLIB rate limit, retry after %s s', response.headers.get('Retry-After'))
        return None
    if response.status_code != 200:
        logger.info('LRCLIB answered %s for %r by %r', response.status_code, track_name, artist_name)
        return None
    try:
        return response.json()
    except ValueError:
        return None


def store(song: Songs, record: dict) -> bool:
    """Saves what LRCLIB answered for the song as its LRCLIB version, which the song never shows
    (services/song_lyrics_versions.py); True when LRCLIB had lyrics for it."""
    song.lyrics_checked_at = timezone.now()
    fields = ['lyrics_checked_at']
    if record.get('instrumental'):
        song.lyrics_not_needed = True
        fields.append('lyrics_not_needed')
    song.save(update_fields=fields)
    found = not record.get('instrumental') and bool(record.get('plainLyrics') or record.get('syncedLyrics'))
    if found:
        song_lyrics_versions.upsert(song, LyricsSource.LRCLIB, lyrics=record.get('plainLyrics') or '',
                                    synced_lyrics=record.get('syncedLyrics') or '',
                                    external_id=str(record.get('id') or ''))
    return found


def upsert(song: Songs) -> Optional[bool]:
    """Looks one song up and stores what LRCLIB has: True with lyrics found (not shown), False with none,
    None when LRCLIB could not be asked (the song stays unchecked)."""
    if song.has_lyrics or not song.artist:
        return False
    with requests.Session() as session:
        record = fetch(song.name, song.artist.name, session)
    return None if record is None else store(song, record)


def songs_to_check(limit: int) -> list:
    """The next songs to look up: those played in the last day that were not looked up yet, or not
    for `RECHECK_AFTER`; then the catalogue's songs never looked up, newest first. Never songs with
    lyrics, without an artist or marked as needing none."""
    lookable = (Songs.objects.filter(has_lyrics=False, lyrics_not_needed=False, artist__isnull=False)
                .select_related('artist'))
    played = StationsNowPlayingHistory.objects.filter(
        timestamp__gte=timezone.now() - RECENT_PLAYS, song__isnull=False,
    ).values('song_id')
    due = Q(lyrics_checked_at__isnull=True) | Q(lyrics_checked_at__lt=timezone.now() - RECHECK_AFTER)
    songs = list(lookable.filter(due, id__in=played)
                 .order_by(F('lyrics_checked_at').asc(nulls_first=True), '-id')[:limit])
    if len(songs) < limit:
        songs += lookable.filter(lyrics_checked_at__isnull=True).exclude(
            id__in=[song.id for song in songs]).order_by('-id')[:limit - len(songs)]
    return songs


def fill_in(limit: int = BATCH_SIZE, pause: float = PAUSE_SECONDS, workers: int = 1) -> dict:
    """Looks up to `limit` songs up, `workers` at a time; stops at the first request that fails
    (LRCLIB out of reach). Requests run in threads; the database is written from this one."""
    counts = {'checked': 0, 'found': 0, 'unreachable': False}
    songs = songs_to_check(limit)
    failed = threading.Event()

    def ask(song):
        if failed.is_set():
            return None
        record = fetch(song.name, song.artist.name, session)
        if record is None:
            failed.set()
        elif pause:
            time.sleep(pause)
        return record

    with requests.Session() as session, ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for song, record in zip(songs, pool.map(ask, songs)):
            if record is None:
                counts['unreachable'] = True
                continue
            counts['checked'] += 1
            counts['found'] += int(store(song, record))
    return counts


def fill_in_for(seconds: Optional[float], batch_size: int = BATCH_SIZE, pause: float = PAUSE_SECONDS,
                workers: int = WORKERS) -> dict:
    """Looks songs up batch after batch until none are left, LRCLIB fails, or `seconds` have passed
    (None: no limit). Returns the totals."""
    deadline = None if seconds is None else time.monotonic() + seconds
    totals = {'checked': 0, 'found': 0, 'unreachable': False}
    while deadline is None or time.monotonic() < deadline:
        counts = fill_in(batch_size, pause, workers)
        totals['checked'] += counts['checked']
        totals['found'] += counts['found']
        if counts['unreachable']:
            totals['unreachable'] = True
            break
        if counts['checked'] < batch_size:
            break
    return totals
