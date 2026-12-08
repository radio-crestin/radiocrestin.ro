"""Fills in the lyrics of songs that have none from LRCLIB (https://lrclib.net), free.

Run by `tasks/fill_in_song_lyrics.py` and the `fill_in_lyrics` command, never while an app waits:
the apps read what is stored. Each song is asked about once (`lyrics_checked_at`); a song LRCLIB
does not know is asked again after `RECHECK_AFTER`, as LRCLIB keeps adding songs. A failed request
(no network, LRCLIB down, the egress proxy, its rate limit) leaves the song unchecked, to be tried
on the next run. Lyrics typed in the admin are never replaced, and songs marked as needing none
(`lyrics_not_needed`) are never asked about.

We are a registered server-side application (env LRCLIB_APP_ID and LRCLIB_API_KEY, from LRCLIB's
developer portal): LRCLIB then allows ~6,000 requests a minute app-wide instead of ~90 per IP.
Without them the lookups still work, anonymously.
"""
import logging
import os
import time
from datetime import timedelta
from typing import Optional

import requests
from django.db.models import F, Q
from django.utils import timezone

from ..models import LyricsSource, Songs, StationsNowPlayingHistory

logger = logging.getLogger(__name__)

API_URL = 'https://lrclib.net/api/get'
TIMEOUT_SECONDS = 10
RECHECK_AFTER = timedelta(days=30)
# LRCLIB asks for requests one at a time, 200-500 ms apart.
PAUSE_SECONDS = 0.3
# Only songs played this recently are looked up: the ones listeners hear.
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


def fetch(track_name: str, artist_name: str) -> Optional[dict]:
    """LRCLIB's record of the song, `{}` when it has none, None when it could not be asked."""
    try:
        response = requests.get(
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
        # Stops the run: the next starts 10 minutes later, normally well past the wait LRCLIB asks for.
        logger.warning('LRCLIB rate limit, retry after %s s', response.headers.get('Retry-After'))
        return None
    if response.status_code != 200:
        logger.info('LRCLIB answered %s for %r by %r', response.status_code, track_name, artist_name)
        return None
    try:
        return response.json()
    except ValueError:
        return None


def upsert(song: Songs) -> Optional[bool]:
    """Looks the song up and stores what LRCLIB has: True with lyrics found, False with none,
    None when LRCLIB could not be asked (the song stays unchecked)."""
    if song.has_lyrics or not song.artist:
        return False
    record = fetch(song.name, song.artist.name)
    if record is None:
        return None
    song.lyrics_checked_at = timezone.now()
    fields = ['lyrics_checked_at']
    if record.get('instrumental'):
        song.lyrics_not_needed = True
        fields.append('lyrics_not_needed')
    elif record.get('plainLyrics') or record.get('syncedLyrics'):
        song.lyrics = (record.get('plainLyrics') or '').strip()
        song.synced_lyrics = (record.get('syncedLyrics') or '').strip()
        song.lyrics_source = LyricsSource.LRCLIB
        fields += ['lyrics', 'synced_lyrics', 'lyrics_source']
    song.save(update_fields=fields)
    return song.has_lyrics


def songs_to_check(limit: int):
    """Songs played in the last day without lyrics, not looked up yet (first) or not for `RECHECK_AFTER`;
    never those marked as needing none."""
    played = StationsNowPlayingHistory.objects.filter(
        timestamp__gte=timezone.now() - RECENT_PLAYS, song__isnull=False,
    ).values('song_id')
    due = Q(lyrics_checked_at__isnull=True) | Q(lyrics_checked_at__lt=timezone.now() - RECHECK_AFTER)
    return (Songs.objects.filter(due, has_lyrics=False, lyrics_not_needed=False, artist__isnull=False, id__in=played)
            .select_related('artist').order_by(F('lyrics_checked_at').asc(nulls_first=True), '-id')[:limit])


def fill_in(limit: int = 50, pause: float = PAUSE_SECONDS) -> dict:
    """Looks up to `limit` songs up; stops at the first request that fails (LRCLIB out of reach)."""
    counts = {'checked': 0, 'found': 0, 'unreachable': False}
    for index, song in enumerate(songs_to_check(limit)):
        if index:
            time.sleep(pause)
        found = upsert(song)
        if found is None:
            counts['unreachable'] = True
            break
        counts['checked'] += 1
        counts['found'] += int(found)
    return counts
