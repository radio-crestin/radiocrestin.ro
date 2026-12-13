import strawberry
import strawberry_django
from typing import Optional, List
from datetime import datetime
from enum import Enum

from django.conf import settings

from .scalars import timestamptz, jsonb
from ..services import station_owners
from ..utils.cdn_proxy import proxy_image_url
from ..services import content_categories, song_recordings
from ..services.thumbnail_copies import copy_of

class OrderDirection(Enum):
    asc = "asc"
    desc = "desc"

OrderDirectionEnum = strawberry.enum(OrderDirection)

@strawberry.input
class PostOrderBy:
    published: Optional[OrderDirectionEnum] = None

@strawberry.input
class ListeningEventInput:
    anonymous_session_id: str
    station_slug: str
    ip_address: str
    user_agent: str
    timestamp: str  # ISO format string
    event_type: str  # 'playlist_request' or 'segment_request'
    bytes_transferred: int
    request_duration: float
    status_code: int
    request_count: Optional[int] = None
    referer: Optional[str] = None

from ..models import (
    Artists,
    Songs,
    Stations,
    Posts,
    StationStreams,
    StationPlaylistItems,
    StationsUptime,
    StationsNowPlaying,
    StationGroups,
    StationToStationGroup,
    ListeningSessions,
)


# `on_demand` is an editors' decision; the apps will get songs' availability when on demand ships.
@strawberry_django.type(model=Artists, exclude=["on_demand"])
class ArtistType:
    id: int = strawberry_django.field()

    @strawberry.field(name="thumbnail_url")
    def proxied_thumbnail_url(self) -> Optional[str]:
        raw = getattr(self, 'thumbnail_url', None)
        return proxy_image_url(raw, width=250, format="webp")


# The lyrics have their own endpoint (/api/v1/songs/<id>/lyrics/); only `has_lyrics` rides along.
@strawberry_django.type(
    model=Songs, exclude=["lyrics", "synced_lyrics", "lyrics_source", "lyrics_sections", "resurse_crestine_url",
                          "lyrics_checked_at", "categories",
                          "synced_lyrics_on_recording", "on_demand", "on_demand_available",
                          # The makers' audio is private; their links reach the apps when the apps show them
                          # (youtube_url below is the resolver that prefers the song's own).
                          "audio", "duration_seconds", "youtube_url", "spotify_url", "apple_music_url"],
)
class SongType:
    id: int = strawberry_django.field()
    artist_id: Optional[int] = strawberry_django.field()
    artist: Optional[ArtistType] = strawberry_django.field()

    # Its moods as slugs (e.g. ["craciun"]): the TV apps show pictures of the same ones more often.
    @strawberry_django.field(prefetch_related=["categories"])
    def categories(self) -> List[str]:
        return content_categories.slugs(self)

    # Its own recording on YouTube (https://www.youtube.com/watch?v=...), once the lyrics worker found it: the
    # apps play it instead of searching YouTube. Null until then.
    @strawberry_django.field(select_related=["recording"])
    def youtube_url(self) -> Optional[str]:
        return song_recordings.youtube_url(self)

    @strawberry.field(name="thumbnail_url")
    def proxied_thumbnail_url(self) -> Optional[str]:
        raw = getattr(self, 'thumbnail_url', None)
        return proxy_image_url(raw, width=250, format="webp")


@strawberry_django.type(model=StationStreams, fields="__all__")
class StationStreamType:
    id: int = strawberry_django.field()
    station_id: int = strawberry_django.field()


@strawberry_django.type(model=StationPlaylistItems, fields="__all__")
class StationPlaylistItemType:
    id: int = strawberry_django.field()
    station_id: int = strawberry_django.field()

    # The uploaded image wins over the manual URL, whose picture is served from
    # our copy once there is one, through our CDN at its full size. The wire
    # field stays `thumbnail_url` so existing clients keep working.
    @strawberry.field(name="thumbnail_url")
    def served_thumbnail_url(self) -> Optional[str]:
        return proxy_image_url(copy_of(self.resolved_thumbnail_url))


# Every field but the owner's own: where it came from and whether it is hidden (hidden ones are never served).
@strawberry_django.type(model=Posts, exclude=["source", "hidden", "hidden_by", "owner_edited_at"])
class PostType:
    id: int = strawberry_django.field()
    station_id: int = strawberry_django.field()


@strawberry_django.type(model=StationsUptime, fields="__all__")
class StationUptimeType:
    id: int = strawberry_django.field()
    station_id: int = strawberry_django.field()
    # Add snake_case aliases for backward compatibility
    is_up: bool = strawberry_django.field()
    latency_ms: Optional[int] = strawberry_django.field()


@strawberry_django.type(model=StationsNowPlaying, fields="__all__")
class StationNowPlayingType:
    id: int = strawberry_django.field()
    station_id: int = strawberry_django.field()
    song_id: Optional[int] = strawberry_django.field()
    listeners: Optional[int] = strawberry_django.field()
    song: Optional[SongType] = strawberry_django.field()


@strawberry_django.type(model=StationToStationGroup, fields="__all__")
class StationToStationGroupType:
    id: int = strawberry_django.field()
    station_id: int = strawberry_django.field()
    group_id: int = strawberry_django.field()


# Excluded (never expose via public GraphQL): playlist_api_key is a secret
# authorizing external playlist updates; visible_to_devices is the private
# station allowlist, an admin-only concern.
# owner: who owns the station is private; only its public contacts show, through email, phone and whatsapp.
@strawberry_django.type(model=Stations, exclude=["playlist_api_key", "visible_to_devices", "hidden_platforms", "owner"])
class StationType:
    id: int = strawberry_django.field()

    # For listeners: the station's own, else its owner's (services/station_owners.shown_contact).
    @strawberry_django.field(name="email", select_related=["owner"])
    def shown_email(self) -> str:
        return station_owners.shown_contact(self, 'public_email')

    @strawberry_django.field(name="phone", select_related=["owner"])
    def shown_phone(self) -> str:
        return station_owners.shown_contact(self, 'phone')

    @strawberry_django.field(name="whatsapp", select_related=["owner"])
    def shown_whatsapp(self) -> str:
        return station_owners.shown_contact(self, 'whatsapp')

    # Where the station shows (Platform keys: web, ios, android, apple_tv, android_tv, desktop;
    # CarPlay and Android Auto follow ios and android); each app shows it only on its own (services/station_platforms.py).
    platforms: List[str] = strawberry_django.field()
    latest_station_uptime_id: Optional[int] = strawberry_django.field()
    latest_station_now_playing_id: Optional[int] = strawberry_django.field()
    # Related fields optimized for the Hasura query
    station_streams: List[StationStreamType] = strawberry_django.field(field_name="station_streams")
    playlist_items: List[StationPlaylistItemType] = strawberry_django.field(field_name="playlist_items")
    uptime: Optional[StationUptimeType] = strawberry_django.field(field_name="latest_station_uptime")
    now_playing: Optional[StationNowPlayingType] = strawberry_django.field(field_name="latest_station_now_playing")

    # Explicitly serialize station_type as a plain lowercase string
    # ("radio" / "tv" / "playlist"). Django choices are exposed as their raw
    # values, so clients receive the exact value strings, never an UPPERCASE
    # GraphQL enum name.
    @strawberry.field(name="station_type")
    def station_type_value(self) -> str:
        return self.station_type

    # Proxy thumbnail through CDN
    @strawberry.field(name="thumbnail_url")
    def proxied_thumbnail_url(self) -> Optional[str]:
        raw = getattr(self, 'thumbnail_url', None)
        return proxy_image_url(raw, width=250, format="webp", max_age=2592000)
    description_action_title: Optional[str] = strawberry_django.field()
    description_link: Optional[str] = strawberry_django.field()
    feature_latest_post: bool = strawberry_django.field()
    facebook_page_id: Optional[str] = strawberry_django.field()

    # Backward-compatible alias for transcode_enabled (renamed from generate_hls_stream)
    @strawberry.field
    def generate_hls_stream(self) -> bool:
        """Backward-compatible alias for transcode_enabled"""
        return self.transcode_enabled

    # Stream URLs
    @strawberry.field
    def hls_stream_url(self) -> Optional[str]:
        """HLS stream URL (AAC 64k, .ts segments — works with hls.js/Safari); None without a live-streaming pod
        (Stations.why_no_live_pod: a private station has none), which would answer 404."""
        if self.has_live_pod:
            return f"https://live.radiocrestin.ro/hls/{self.slug}/index.m3u8"
        return None

    @strawberry.field
    def hls_dvr_stream_url(self) -> Optional[str]:
        """DVR HLS playlist: same stream with a 1-hour seek-back window.

        Apps switch to it only when the user rewinds; absence in the payload
        means "no DVR" (older caches / no live-streaming pod).
        """
        if self.has_live_pod:
            return f"https://live.radiocrestin.ro/hls/{self.slug}/dvr.m3u8"
        return None

    @strawberry.field
    def dash_stream_url(self) -> Optional[str]:
        """Deprecated: DASH/Opus has been removed. Returns None for backward compatibility."""
        return None

    @strawberry.field
    def proxy_stream_url(self) -> Optional[str]:
        """Generate proxy stream URL for the station"""
        return f"https://proxy.radio-crestin.com/{self.stream_url}"

    @strawberry.field
    def radio_crestin_listeners(self) -> Optional[int]:
        """Get listener count specific to radio-crestin platform from real-time analytics"""
        try:
            # Check if listener counts were pre-loaded
            if hasattr(self, '_listener_counts_cache'):
                return self._listener_counts_cache.get('radio_crestin', 0)
            
            # Fallback to individual query if not pre-loaded
            # Get count of unique active listeners from ListeningSessions
            # Active = had activity in the last 60 seconds
            return ListeningSessions.get_active_listeners_count(station=self, minutes=1)
        except Exception as e:
            if settings.DEBUG:
                raise e
            # Fallback to 0 if there's an error accessing the sessions
            return 0

    # Custom posts resolver to handle limit and order_by
    @strawberry.field
    def posts(
        self,
        limit: Optional[int] = None,
        order_by: Optional[PostOrderBy] = None
    ) -> List[PostType]:
        """Get posts with limit and ordering support, optimized to use prefetched data when available"""
        from ..models import Posts

        # Check if posts are already prefetched or cached to avoid N+1 queries
        if hasattr(self, '_prefetched_objects_cache') and 'posts' in self._prefetched_objects_cache:
            # Use prefetched data - it's already ordered by -published from the main query
            posts = list(self._prefetched_objects_cache['posts'])

            # Apply custom ordering if different from default
            if order_by and order_by.published and order_by.published != OrderDirection.desc:
                posts.sort(key=lambda p: p.published)

            # Apply limit
            if limit:
                posts = posts[:limit]

            return posts
        elif hasattr(self, '_posts_cache'):
            # Use cached posts if available
            posts = self._posts_cache
            
            # Apply custom ordering if different from default
            if order_by and order_by.published and order_by.published != OrderDirection.desc:
                posts = sorted(posts, key=lambda p: p.published)
            elif order_by and order_by.published and order_by.published == OrderDirection.desc:
                posts = sorted(posts, key=lambda p: p.published, reverse=True)
            
            # Apply limit
            if limit:
                posts = posts[:limit]
            
            return posts
        else:
            # Fallback to individual query if not prefetched
            queryset = Posts.objects.filter(station=self, hidden=False)

            # Apply ordering
            if order_by and order_by.published:
                if order_by.published == OrderDirection.desc:
                    queryset = queryset.order_by('-published')
                else:
                    queryset = queryset.order_by('published')
            else:
                # Default ordering
                queryset = queryset.order_by('-published')

            # Apply limit
            if limit:
                queryset = queryset[:limit]

            return list(queryset)

    # Additional computed fields for backward compatibility
    @strawberry.field
    def total_listeners(self) -> Optional[int]:
        """Get total listener count from both now playing data and radio-crestin analytics"""
        try:
            # Check if listener counts were pre-loaded
            if hasattr(self, '_listener_counts_cache'):
                total = self._listener_counts_cache.get('total', 0)
                return total if total > 0 else None
            
            # Fallback to individual calculation if not pre-loaded
            # Get radio-crestin specific listeners from real-time analytics
            radio_crestin_count = ListeningSessions.get_active_listeners_count(station=self, minutes=1)

            # Get external listeners from latest now playing data
            external_count = 0
            if hasattr(self, 'latest_station_now_playing') and self.latest_station_now_playing:
                external_count = self.latest_station_now_playing.listeners or 0

            # Return the combined count
            # Note: This assumes external sources don't overlap with radio-crestin listeners
            total = radio_crestin_count + external_count
            return total if total > 0 else None

        except Exception as e:
            if settings.DEBUG:
                raise e
            # Fallback to just external count if there's an error
            if hasattr(self, 'latest_station_now_playing') and self.latest_station_now_playing:
                return self.latest_station_now_playing.listeners
            return None

    @strawberry.field
    def reviews(self, info: strawberry.Info) -> List["ReviewType"]:
        """Get verified reviews for this station.

        Returns empty array by default. Only fetches actual reviews when
        include_reviews=true is passed in the request query parameters.
        """
        # Check if include_reviews is enabled in the request
        include_reviews = False
        if hasattr(info.context, 'request'):
            include_reviews = info.context.request.GET.get('include_reviews', '').lower() == 'true'

        if not include_reviews:
            return []

        from ..models import Reviews as ReviewsModel
        from ..services.review_service import reply_time

        reviews = ReviewsModel.objects.filter(
            station_id=self.id,
            verified=True
        ).order_by('-created_at')

        return [
            ReviewType(
                id=r.id,
                station_id=None,
                song_id=r.song_id,
                stars=r.stars,
                message=r.message,
                user_identifier=None,
                created_at=r.created_at.isoformat(),
                updated_at=r.updated_at.isoformat(),
                verified=None,
                station_reply=r.public_reply or None,
                station_reply_at=reply_time(r),
            )
            for r in reviews
        ]

    @strawberry.field
    def reviews_stats(self) -> "ReviewsStatsType":
        """Get review statistics for this station.

        Uses batch-loaded _reviews_stats_cache when available to avoid N+1 queries.
        """
        # Use cached stats if available (batch loaded in queries.py)
        if hasattr(self, '_reviews_stats_cache'):
            cache = self._reviews_stats_cache
            return ReviewsStatsType(
                number_of_reviews=cache['count'],
                average_rating=cache['avg_rating']
            )

        # Fallback to individual query
        from django.db.models import Avg, Count
        from ..models import Reviews as ReviewsModel

        stats = ReviewsModel.objects.filter(
            station_id=self.id,
            verified=True
        ).aggregate(
            count=Count('id'),
            avg_rating=Avg('stars')
        )

        return ReviewsStatsType(
            number_of_reviews=stats['count'] or 0,
            average_rating=round(stats['avg_rating'] or 0.0, 2)
        )


@strawberry_django.type(model=StationGroups, fields="__all__")
class StationGroupType:
    id: int = strawberry_django.field()
    station_to_station_groups: List[StationToStationGroupType] = strawberry_django.field(field_name="station_to_station_groups")


# Review types for GraphQL API
@strawberry.type
class ReviewsStatsType:
    """Statistics about reviews for a station"""
    number_of_reviews: int
    average_rating: float


@strawberry.type
class ReviewType:
    id: int
    station_id: int
    song_id: Optional[int]
    stars: int
    message: Optional[str]
    # Always null: kept for older clients' queries. The device id a review was written with is private: an update
    # from it may change the review's email.
    user_identifier: Optional[str]
    created_at: str
    updated_at: str
    verified: bool
    # The station's public reply (plain text, newlines kept) and when it was written or last edited; null when
    # there is none or staff hid it. The reviewer's email is never served.
    station_reply: Optional[str] = None
    station_reply_at: Optional[str] = None


@strawberry.input
class SubmitReviewInput:
    station_id: Optional[int] = None
    station_slug: Optional[str] = None
    song_id: Optional[int] = None
    stars: int = 5  # Default to 5 stars, validated in service to be 0-5
    message: Optional[str] = None
    user_identifier: Optional[str] = None
    # Optional and private: only to email the reviewer the station's reply. Empty keeps the one given before.
    email: Optional[str] = None


@strawberry.type
class SubmitReviewResponse:
    success: bool
    message: str
    review: Optional[ReviewType] = None
    created: bool = False


@strawberry.input
class DeleteReviewInput:
    station_id: Optional[int] = None
    station_slug: Optional[str] = None
    song_id: Optional[int] = None


@strawberry.type
class DeleteReviewResponse:
    success: bool
    message: str


@strawberry.input
class AnalyticsEventInput:
    name: str
    info: Optional[jsonb] = None


@strawberry.type
class AnalyticsEventResponse:
    id: Optional[int] = None


@strawberry.type
class StationMetadataType:
    """Lightweight station metadata - only uptime + now_playing."""
    id: int
    slug: str
    title: str
    uptime: Optional["StationMetadataUptimeType"]
    now_playing: Optional["StationMetadataNowPlayingType"]


@strawberry.type
class StationMetadataUptimeType:
    """Uptime info for metadata endpoint."""
    is_up: bool
    latency_ms: Optional[int]
    timestamp: str


@strawberry.type
class StationMetadataNowPlayingType:
    """Now playing info for metadata endpoint."""
    timestamp: str
    listeners: Optional[int]
    song: Optional["StationMetadataSongType"]
    # When 0:00 of the song's recording played, measured from the station's audio; synced lyrics
    # timed on the recording (their `synced_to_recording`) count from it. Null until measured.
    recording_started_at: Optional[str] = None
    # Seconds of the recording the station plays each second: lyrics time = (now - recording_started_at)
    # * recording_rate. Null until measured (then 1).
    recording_rate: Optional[float] = None


@strawberry.type
class StationMetadataSongType:
    """Song info for metadata endpoint."""
    id: int
    name: str
    thumbnail_url: Optional[str]
    artist: Optional["StationMetadataArtistType"]
    # Whether /api/v1/songs/<id>/lyrics/ has words for it.
    has_lyrics: bool = False
    # Its own recording on YouTube, once the lyrics worker found it; null until then (SongType.youtube_url).
    youtube_url: Optional[str] = None
    # Its moods as slugs (e.g. ["craciun"]): the TV apps show pictures of the same ones more often.
    categories: List[str] = strawberry.field(default_factory=list)


@strawberry.type
class StationMetadataArtistType:
    """Artist info for metadata endpoint."""
    id: int
    name: str
    thumbnail_url: Optional[str]


@strawberry.type
class StationMetadataHistoryEntryType:
    """A single historical metadata record."""
    timestamp: str
    listeners: Optional[int]
    song: Optional[StationMetadataSongType]
    recording_started_at: Optional[str] = None
    recording_rate: Optional[float] = None


@strawberry.type
class StationMetadataHistoryType:
    """Historical metadata for a station in a time range."""
    station_id: int
    station_slug: str
    station_title: str
    from_timestamp: int
    to_timestamp: int
    count: int
    history: List[StationMetadataHistoryEntryType]


@strawberry.type
class GetStationsResponse:
    """
    Response type that exactly matches the Hasura GetStations query structure.
    This ensures complete backward compatibility for existing clients.
    """
    stations: List[StationType]
    station_groups: List[StationGroupType]

@strawberry.type
class SubmitListeningEventsResponse:
    success: bool
    message: str
    processed_count: int

@strawberry.type
class TriggerMetadataFetchResponse:
    success: bool
    message: str

@strawberry.input
class CreateShareLinkInput:
    anonymous_id: str  # anonymous_id of the user
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None

@strawberry.type
class ShareLinkData:
    share_id: str
    url: str
    share_message: str
    visit_count: int
    created_at: str
    is_active: bool
    share_section_title: Optional[str] = None
    share_section_message: Optional[str] = None
    share_station_message: Optional[str] = None

@strawberry.type
class CreateShareLinkResponse:
    success: bool
    message: str
    share_link: Optional[ShareLinkData] = None

@strawberry.type
class GetShareLinkResponse:
    success: bool
    message: str
    anonymous_id: Optional[str] = None
    share_link: Optional[ShareLinkData] = None


# --- Streaming Pod Metadata Reporting ---

@strawberry.input
class ReportStationMetadataInput:
    station_slug: str
    song_title: Optional[str] = None
    song_artist: Optional[str] = None
    thumbnail_url: Optional[str] = None
    listeners: Optional[int] = None
    raw_title: Optional[str] = None
    timestamp_source: str = 'scraper'  # id3_metadata, scraper
    id3_timestamp: Optional[str] = None  # ISO format
    scraper_timestamp: Optional[str] = None  # ISO format
    dirty_metadata: bool = True


@strawberry.type
class ReportStationMetadataResponse:
    success: bool
    message: str
    song_id: Optional[int] = None
    thumbnail_url: Optional[str] = None
    # The song exactly as /stations-metadata serves it (names after
    # server-side cleaning, the proxied thumbnail) and the history timestamp
    # it was filed under; pods put the song in the HLS playlist.
    song_title: Optional[str] = None
    song_artist: Optional[str] = None
    song_artist_id: Optional[int] = None
    song_thumbnail_url: Optional[str] = None
    history_timestamp: Optional[datetime] = None


# --- Streaming Pod Config Query Types ---

@strawberry.type
class StationScraperConfigType:
    category_slug: str
    url: str
    priority: int
    dirty_metadata: bool
    split_character: str
    station_name_regex: Optional[str]
    artist_regex: Optional[str]
    title_regex: Optional[str]


@strawberry.type
class StationStreamingConfigType:
    station_id: int
    slug: str
    title: str
    stream_url: str
    transcode_enabled: bool
    metadata_timestamp_source: str
    metadata_scrape_interval: int
    id3_metadata_delay_offset: float
    config_version: int
    scrapers: List[StationScraperConfigType]
