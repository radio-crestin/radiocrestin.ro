import logging
from datetime import datetime
from typing import Optional

from django.db import transaction
from django.utils import timezone

from superapp.apps.radio_crestin.services import audio_identification, song_variants
from superapp.apps.radio_crestin.services.history_timeline import (
    place_report,
)
from superapp.apps.radio_crestin.services.song_text import clean_song_text
from superapp.apps.radio_crestin.services.song_thumbnail import screen_song_thumbnail_url
from superapp.apps.radio_crestin.services.thumbnail_copies import copy_thumbnail_later
from superapp.apps.radio_crestin.models import (
    Stations, StationsNowPlaying, StationsNowPlayingHistory,
    Songs, SongVariantSource,
)
from superapp.apps.radio_crestin.utils.cdn_proxy import (
    metadata_song_thumbnail_url,
)

logger = logging.getLogger(__name__)


def _parse_iso_timestamp(iso_str: Optional[str]) -> Optional[datetime]:
    if not iso_str:
        return None
    return datetime.fromisoformat(iso_str.replace('Z', '+00:00'))


def not_the_station_name(text, station):
    """None when `text` is just the station's name ("RVE Oradea" while it plays nothing)."""
    return None if text and text.casefold() == station.title.casefold() else text


class PodMetadataService:

    @staticmethod
    @transaction.atomic
    def report_metadata(input) -> dict:
        # The row lock serialises reports for one station (two pods report
        # it during a rolling update), which stamp_history_row needs to keep
        # the station's history strictly increasing. FOR NO KEY UPDATE
        # conflicts with itself but not with the key-share lock that
        # inserts referencing the station take (listening sessions, reviews,
        # history), so those never wait for this transaction.
        station = Stations.objects.select_for_update(no_key=True).get(
            slug=input.station_slug, disabled=False)
        song_title = not_the_station_name(clean_song_text(input.song_title), station)
        song_artist = not_the_station_name(clean_song_text(input.song_artist), station)
        if input.song_title and song_title is None:
            logger.warning("Ignoring non-title %r reported for %s",
                           input.song_title, input.station_slug)
        song_thumbnail_url = screen_song_thumbnail_url(input.thumbnail_url)

        # The song, found by any spelling of it or made (song_variants.py). Pods re-report the playing
        # song every 30 s or so: a spelling seen before is one indexed lookup and no write.
        song = None
        if song_title:
            song = song_variants.find_or_create(
                song_title, song_artist,
                song_variants.Sent(raw_title=input.raw_title or '', name=input.song_title or '',
                                   artist=input.song_artist or '', station_id=station.id, source=SongVariantSource.POD),
                thumbnail_url=song_thumbnail_url, dirty_metadata=input.dirty_metadata)
            if song:
                copy_thumbnail_later(song.thumbnail_url)
        artist = song.artist if song else None

        now = timezone.now()
        id3_ts = _parse_iso_timestamp(input.id3_timestamp)
        scraper_ts = _parse_iso_timestamp(input.scraper_timestamp)

        # Read previous state
        previous = StationsNowPlaying.objects.filter(
            station_id=station.id
        ).values('song_id', 'listeners', 'timestamp', 'raw_data').first()

        new_song_id = song.id if song else None
        raw_data = {'raw_title': input.raw_title or ''}
        if audio_identification.holds(previous, new_song_id, now):
            # The station's audio named the song and this report brings no new title
            # (services/audio_identification.py): the song stays.
            song = Songs.objects.select_related('artist').filter(id=previous['song_id']).first()
            artist = song.artist if song else None
            new_song_id, song_thumbnail_url, raw_data = previous['song_id'], None, previous['raw_data']
        # A song change is dated by when it started in the stream.
        placed = place_report(station.id, previous, new_song_id,
                              input.listeners, scraper_ts or id3_ts or now, now)
        stamp = placed.history

        # Resolve thumbnail: prefer input, fallback to song's stored thumbnail
        thumbnail_url = song_thumbnail_url
        if not thumbnail_url and song and song.thumbnail_url:
            thumbnail_url = song.thumbnail_url

        now_playing_fields = {
            'timestamp': placed.song_started_at,
            'song': song,
            'listeners': input.listeners,
            'thumbnail_url': thumbnail_url,
            'raw_data': raw_data,
            'error': None,
        }
        # Another play starts: the last one's measured recording start no longer applies
        # (services/audio_sync.py measures this one).
        if previous is None or previous['timestamp'] != placed.song_started_at or previous['song_id'] != new_song_id:
            now_playing_fields['recording_started_at'] = None
            now_playing_fields['recording_rate'] = None
        now_playing, _ = StationsNowPlaying.objects.update_or_create(
            station_id=station.id, defaults=now_playing_fields,
        )

        if stamp is not None:
            StationsNowPlayingHistory.objects.create(
                station_id=station.id,
                timestamp=stamp.timestamp,
                song_started_at=stamp.song_started_at,
                song=song,
                listeners=input.listeners,
                id3_timestamp=id3_ts,
                scraper_timestamp=scraper_ts,
                timestamp_source=input.timestamp_source,
            )

        # Update denormalized FK (set once: the now playing row is reused)
        if station.latest_station_now_playing_id != now_playing.id:
            Stations.objects.filter(id=station.id).update(
                latest_station_now_playing=now_playing
            )

        # The song exactly as the API serves it (cleaned names, proxied
        # thumbnail), so pods can put it in the HLS playlist. `artist` is
        # the song's artist: the song was looked up by it.
        song_artist_row = artist if song else None
        return {
            'song_id': new_song_id,
            'song_title': song.name if song else None,
            'song_artist': song_artist_row.name if song_artist_row else None,
            'song_artist_id': song_artist_row.id if song_artist_row else None,
            'song_thumbnail_url': (
                metadata_song_thumbnail_url(song.thumbnail_url) if song else None
            ),
            'thumbnail_url': thumbnail_url,
            'history_timestamp': stamp.timestamp if stamp else None,
        }
