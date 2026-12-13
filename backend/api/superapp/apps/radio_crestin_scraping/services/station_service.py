import logging
from dataclasses import replace
from typing import List, Optional, Dict, Any

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from superapp.apps.radio_crestin.models import (
    Stations, StationsNowPlaying, StationsNowPlayingHistory,
    Songs, Posts, PostSource
)
from superapp.apps.radio_crestin.models import SongVariantSource
from superapp.apps.radio_crestin.services import audio_identification, song_variants
from superapp.apps.radio_crestin.services.history_timeline import (
    place_report,
)
from superapp.apps.radio_crestin.services.song_text import clean_song_text
from superapp.apps.radio_crestin.services.song_thumbnail import screen_song_thumbnail_url
from superapp.apps.radio_crestin.services.thumbnail_copies import copy_thumbnail_later
from ..utils.data_types import (
    StationNowPlayingData,
    StationRssFeedData, SongData
)

logger = logging.getLogger(__name__)


class StationService:
    """Service layer for station data operations"""

    @staticmethod
    def get_stations_with_metadata_fetchers():
        """Stations Celery scrapes every 30 seconds: every enabled station
        without a streaming pod, that is without Live Transcoding or not public.

        A transcoded public station's streaming pod scrapes it; the stream
        controller starts pods only for the public stations the API lists, so a
        private one has none (RVE Rădăuți, Sovata, Făgăraș and Câmpulung
        Moldovenesc had no song for a week, found on 2026-12-09). The timestamp source
        ('id3_metadata' or 'scraper') only chooses how that pod notices a new
        song, so it is not a filter here: a station without a pod has nothing
        else watching it. Filtering on it froze Radio Ekklesia, RVE Sibiu and
        Radio Flacăra Rusaliilor (no transcoding, 'id3_metadata') on their
        last song from 2026-05-03 (found on 2026-12-08).
        """
        return Stations.objects.select_related().prefetch_related(
            'station_metadata_fetches__station_metadata_fetch_category'
        ).filter(disabled=False).filter(Q(transcode_enabled=False) | Q(is_public=False))

    @staticmethod
    def get_stations_with_rss_feeds():
        """Get stations that have RSS feeds configured"""
        return Stations.objects.filter(
            disabled=False,
            rss_feed__isnull=False
        ).exclude(rss_feed='')

    @staticmethod
    def get_all_active_stations():
        """Get all active stations"""
        return Stations.objects.filter(disabled=False)

    @staticmethod
    @transaction.atomic
    def upsert_station_now_playing(station_id: int, data: StationNowPlayingData, dirty_metadata: bool = True) -> bool:
        """Upsert station now playing data"""
        try:
            # Lock the station row for the whole transaction: it serialises
            # writers of this station, so the history row below is placed
            # after the newest one (history_timeline.stamp_history_row).
            # FOR NO KEY UPDATE, so inserts that only reference the station
            # do not wait for it.
            Stations.objects.select_for_update(no_key=True).filter(
                id=station_id).values_list('id', flat=True).first()

            # Get or create song if we have song data
            song = None
            current_song = StationService._clean_song(data.current_song, station_id)
            if current_song and (current_song.name or current_song.artist):
                song = StationService._upsert_song(current_song, dirty_metadata, station_id, data.current_song)
                if song:
                    copy_thumbnail_later(song.thumbnail_url)

            # Capture previous state before update (1 indexed single-row SELECT)
            previous = StationsNowPlaying.objects.filter(
                station_id=station_id
            ).values('song_id', 'listeners', 'timestamp', 'raw_data').first()

            # A scrape has no stream position: a song is dated when its
            # station's server began it, when the server says (Shoutcast's
            # /played), else when the scrape first saw it, up to a scrape
            # interval late. `data.timestamp` is only when this scrape ran.
            now = timezone.now()
            song_start = min(data.song_started_at or now, now)
            raw_data, error = data.raw_data, data.error
            if audio_identification.holds(previous, song.id if song else None, now):
                # The station's audio named the song and this scrape brings no new
                # title (services/audio_identification.py): the song stays.
                song = Songs.objects.filter(id=previous['song_id']).first()
                raw_data, error = previous['raw_data'], None
            placed = place_report(station_id, previous,
                                  song.id if song else None, data.listeners,
                                  song_start, now)

            # Upsert station now playing record
            now_playing, created = StationsNowPlaying.objects.update_or_create(
                station_id=station_id,
                defaults={
                    'timestamp': placed.song_started_at,
                    'song': song,
                    'listeners': data.listeners,
                    'raw_data': raw_data,
                    'error': error,
                }
            )

            # Write history when metadata changes (song or listener count)
            if placed.history is not None:
                StationsNowPlayingHistory.objects.create(
                    station_id=station_id,
                    timestamp=placed.history.timestamp,
                    song_started_at=placed.history.song_started_at,
                    song=song,
                    listeners=data.listeners,
                )

            # Update station's latest_station_now_playing reference
            Stations.objects.filter(id=station_id).update(
                latest_station_now_playing=now_playing
            )

            logger.info(f"{'Created' if created else 'Updated'} now playing for station {station_id}")
            return True

        except Exception as error:
            if settings.DEBUG:
                raise
            logger.error(f"Error upserting station now playing for station {station_id}: {error}")
            return False


    @staticmethod
    @transaction.atomic
    def upsert_station_posts(station_id: int, rss_data: StationRssFeedData) -> bool:
        """Upsert station posts from RSS feed data; a post whose owner's version staff approved keeps it."""
        if not rss_data.posts:
            return True

        try:
            posts_to_create = []
            posts_to_update = []

            for post_data in rss_data.posts:
                try:
                    # Check if post already exists
                    existing_post = Posts.objects.filter(
                        station_id=station_id,
                        link=post_data.link
                    ).first()

                    if existing_post and (existing_post.owner_edited_at is not None
                                          or existing_post.source == PostSource.OWNER):
                        continue  # its owner's version stands (partners services/content_changes.py)
                    if existing_post:
                        # Update existing post
                        existing_post.title = post_data.title
                        existing_post.description = post_data.description
                        existing_post.published = post_data.published
                        posts_to_update.append(existing_post)
                    else:
                        # Create new post
                        posts_to_create.append(Posts(
                            station_id=station_id,
                            title=post_data.title,
                            link=post_data.link,
                            description=post_data.description,
                            published=post_data.published
                        ))

                except Exception as post_error:
                    if settings.DEBUG:
                        raise
                    logger.error(f"Error processing post {post_data.link}: {post_error}")
                    continue

            # Bulk operations
            if posts_to_create:
                Posts.objects.bulk_create(posts_to_create, ignore_conflicts=True)
                logger.info(f"Created {len(posts_to_create)} new posts for station {station_id}")

            if posts_to_update:
                Posts.objects.bulk_update(
                    posts_to_update,
                    ['title', 'description', 'published']
                )
                logger.info(f"Updated {len(posts_to_update)} posts for station {station_id}")

            return True

        except Exception as error:
            if settings.DEBUG:
                raise
            logger.error(f"Error upserting posts for station {station_id}: {error}")
            return False

    @staticmethod
    def _clean_song(song_data: Optional[SongData], station_id: int) -> Optional[SongData]:
        """`song_data` without names that are not song text (song_text.py)
        and without a station logo as its thumbnail (song_thumbnail.py)."""
        if song_data is None:
            return None
        name = clean_song_text(song_data.name)
        if song_data.name and name is None:
            logger.warning("Ignoring non-title %r scraped for station %s",
                           song_data.name, station_id)
        return replace(
            song_data, name=name, artist=clean_song_text(song_data.artist),
            thumbnail_url=screen_song_thumbnail_url(song_data.thumbnail_url))

    @staticmethod
    def _upsert_song(song_data: SongData, dirty_metadata: bool = True, station_id: Optional[int] = None,
                     sent: Optional[SongData] = None) -> Optional[Songs]:
        """The song a scrape names, found by any spelling of it or made (song_variants.py); `sent` is
        the scrape as received, kept with a new spelling."""
        sent = sent or song_data
        try:
            return song_variants.find_or_create(
                song_data.name, song_data.artist,
                song_variants.Sent(raw_title=sent.raw_title or '', name=sent.name or '', artist=sent.artist or '',
                                   station_id=station_id, source=SongVariantSource.SCRAPER),
                thumbnail_url=song_data.thumbnail_url, dirty_metadata=dirty_metadata)
        except Exception as error:
            if settings.DEBUG:
                raise
            logger.error(f"Error upserting song {song_data.name}: {error}")
            return None

    @staticmethod
    def delete_old_data(days_to_keep: int = 30):
        """Delete old station data beyond specified days"""
        from datetime import timedelta

        cutoff_date = timezone.now() - timedelta(days=days_to_keep)

        try:
            # Delete old posts, never one its owner wrote, changed, hid or has changes waiting for (the feed would
            # bring back the original)
            deleted_posts = Posts.objects.filter(
                created_at__lt=cutoff_date, source=PostSource.FEED, owner_edited_at__isnull=True, hidden=False,
            ).exclude(content_changes__status='pending').delete()

            logger.info(f"Deleted {deleted_posts[0]} old posts")

        except Exception as error:
            if settings.DEBUG:
                raise
            logger.error(f"Error deleting old data: {error}")
            return False

        return True
