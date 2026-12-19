"""A station's ICY delay offset (Stations.id3_metadata_delay_offset), set from its own audio.

A station's ICY title comes seconds before or after its song (measured on 46 stations: a median
2.7 s, 10 s or more for one song in ten; Cross One 10-12 s early). The pods date each song by when
they read its title minus this offset (metadata_monitor.py), so the playlist's title tags and the
API's song starts follow the title, not the audio. For each song whose recording we have, the
live sync measures the delay (audio_sync: when the pod read the title minus when the song started
to be heard). Once SONGS songs are measured, the offset becomes the median of the newest SONGS,
when it is backed by another of them (within AGREE_SECONDS: crossfades and intros vary from song to
song) and moves by at least MIN_CHANGE; config_version tells the pods to reload. Off for a station
whose `id3_metadata_delay_offset_auto` is off.
"""
import logging
from datetime import timedelta
from typing import Optional

from django.db.models import F
from django.utils import timezone

from ..models import Stations, StationsNowPlayingHistory

logger = logging.getLogger(__name__)

SONGS = 3
AGREE_SECONDS = 2.0
MIN_CHANGE = 0.5
# The pods clamp the offset to ±30 s (metadata_monitor.MAX_DELAY_OFFSET).
MAX_OFFSET = 30.0
# Older measurements may describe a station whose setup has changed since.
LOOKBACK = timedelta(days=7)


def measured_delay(delays: list[float]) -> Optional[float]:
    """The median of `delays` (SONGS of them), when another one is within AGREE_SECONDS of it."""
    if len(delays) < SONGS:
        return None
    ordered = sorted(delays)
    middle = ordered[len(ordered) // 2]
    if min(abs(middle - other) for index, other in enumerate(ordered) if index != len(ordered) // 2) > AGREE_SECONDS:
        return None
    return max(-MAX_OFFSET, min(MAX_OFFSET, round(middle, 1)))


def upsert(station_id: int) -> Optional[float]:
    """Sets the station's offset from its newest measured songs; the new offset, or None."""
    station = Stations.objects.filter(id=station_id, id3_metadata_delay_offset_auto=True).only(
        'id', 'slug', 'id3_metadata_delay_offset').first()
    if station is None:
        return None
    plays = (StationsNowPlayingHistory.objects
             .filter(station_id=station_id, icy_delay_seconds__isnull=False,
                     song_started_at__gte=timezone.now() - LOOKBACK)
             .order_by('-song_started_at').values_list('song_started_at', 'icy_delay_seconds').distinct())
    delays = [delay for _, delay in plays[:SONGS]]
    offset = measured_delay(delays)
    if offset is None or abs(offset - station.id3_metadata_delay_offset) < MIN_CHANGE:
        return None
    Stations.objects.filter(id=station_id).update(
        id3_metadata_delay_offset=offset, id3_metadata_delay_offset_measured_at=timezone.now(),
        config_version=F('config_version') + 1)
    logger.info('Station %s: ICY delay offset %.1f s -> %.1f s (songs: %s)', station.slug,
                station.id3_metadata_delay_offset, offset, delays)
    return offset
