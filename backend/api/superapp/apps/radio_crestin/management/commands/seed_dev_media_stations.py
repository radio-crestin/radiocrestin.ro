"""Dev-only seed data: private test stations for media playback QA.

Creates private (is_public=False) test stations exercising every playlist
item type (audio / video / youtube / youtube_playlist), an HLS VOD stream,
HLS videos with subtitles, and a live-style HLS TV station, allowlisted to
the given device ids.
Idempotent: re-running updates station fields and replaces playlist items
and streams in place.
"""

import re
import urllib.request
from pathlib import Path

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.utils import timezone

from superapp.apps.radio_crestin.models import (
    AppUsers,
    PlaylistItemType,
    StationKind,
    StationPlaylistItems,
    Stations,
    StationsMetadataFetch,
    StationStreams,
)
from superapp.apps.radio_crestin.signals.auto_create_id3_fetcher import STREAM_ID3_SLUG

# Stable public media used by the test stations.
YOUTUBE_VIDEO_URL = 'https://www.youtube.com/watch?v=M7lc1UVf-VE'  # YouTube IFrame API demo video
# Playlist referenced by the official YouTube IFrame Player API docs (cuePlaylist example)
YOUTUBE_PLAYLIST_URL = 'https://www.youtube.com/playlist?list=PLC77007E23FF423C6'
# Short (10s, 720p) MP4 clip; the classic gtv-videos-bucket samples were retired.
BIG_BUCK_BUNNY_MP4 = 'https://test-videos.co.uk/vids/bigbuckbunny/mp4/h264/720/Big_Buck_Bunny_720_10s_5MB.mp4'
SINTEL_TRAILER_MP4 = 'https://media.w3.org/2010/05/sintel/trailer.mp4'
SOUNDHELIX_MP3 = 'https://www.soundhelix.com/examples/mp3/SoundHelix-Song-1.mp3'
MUX_HLS_VOD = 'https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8'
# The TV channel's stand-in: the fireplace's embers on our own CDN, which
# loop. No outside host: the user did not want Unified Streaming's live demo
# fetched (it replaced Red Bull TV's, which 404 on every variant from
# 2026-12-11). A live channel from elsewhere only with the user's yes.
TV_TEST_HLS = 'https://cdn.radiocrestin.ro/background-videos/fireplace-embers/37941143ed/master.m3u8'


def unsplash(photo_id):
    """A square picture of the background-pictures list, sized for artwork.

    The CDN's image proxy fetches only allow-listed hosts, and Unsplash is not
    one: the seed stores these pictures in the public storage (`SeedPictures`).
    """
    return f'https://images.unsplash.com/photo-{photo_id}?w=600&h=600&fit=crop&q=80&fm=jpg'


UNSPLASH_PHOTO_ID = re.compile(r'^https://images\.unsplash\.com/photo-([\w-]+)\?')


class SeedPictures:
    """Copies the seed's Unsplash pictures into the public storage.

    The apps load artwork through the CDN, which refuses Unsplash; the public
    storage is one of its sources. A picture already stored is reused, so a
    re-run uploads nothing. Prod pods cannot reach Unsplash: there, pass
    `--pictures-dir` with the files `photo-<id>.jpg` downloaded beforehand.
    """

    def __init__(self, folder, warn):
        self.folder = Path(folder) if folder else None
        self.warn = warn

    def attach(self, obj, url):
        match = UNSPLASH_PHOTO_ID.match(url or '')
        if not match:
            return
        photo_id = match.group(1)
        field = obj.thumbnail
        name = f'{field.field.upload_to}dev-seed-{photo_id}.jpg'
        if not field.storage.exists(name):
            content = self._read(photo_id, url)
            if content is None:
                return
            name = field.storage.save(name, ContentFile(content))
        field.name = name
        obj.save()

    def _read(self, photo_id, url):
        try:
            if self.folder:
                return (self.folder / f'photo-{photo_id}.jpg').read_bytes()
            with urllib.request.urlopen(url, timeout=15) as response:
                return response.read()
        except OSError as error:
            self.warn(f'Picture {photo_id} not stored: {error}')
            return None


# Apple's HLS samples with subtitle renditions (WebVTT), to check that the
# apps show the stream's subtitles: English, and many languages.
APPLE_BIPBOP_SUBTITLES_HLS = 'https://devstreaming-cdn.apple.com/videos/streaming/examples/img_bipbop_adv_example_fmp4/master.m3u8'
APPLE_BIPBOP_SUBTITLES_TS_HLS = 'https://devstreaming-cdn.apple.com/videos/streaming/examples/img_bipbop_adv_example_ts/master.m3u8'
APPLE_MULTILANGUAGE_SUBTITLES_HLS = 'https://devstreaming-cdn.apple.com/videos/streaming/examples/adv_dv_atmos/main.m3u8'

# First 25 videos (playlist positions 1-25, newest first) of the BCEV Live
# YouTube playlist (list=PLT0o16dku1NHDiS4rDXqwCgfMN1AQuCq2). Snapshot taken
# 2026-07-12; the playlist held 646 videos, so the remaining 621 are skipped
# to keep the test station a reasonable size. Every video is titled
# "BCEV Live" on YouTube, so items are numbered by playlist position to stay
# distinguishable in the app.
BCEV_LIVE_VIDEO_IDS = [
    'X3RvK_bJris', 'OvT6Ihluo5Q', 'm5B4pNkxsNA', 'A-73SwiT9YE', 'nWogqJs1DFY',
    'DNL872CNIYs', 'efS6mUk26RI', 'ht3ptf3DzF0', '3Xs-wT41WFM', 'FSLhnGCB2bk',
    'HGL33as3zXo', '7Sm6v0UnAbE', 'LHZN62__pTA', 'sV86wQkG-QY', 'a4DQT9MJ9WE',
    'CIMYAObQ1M0', 'X6cVys7J0zg', 'i1uQZJKV_9s', 'oItualjByss', 'j1DsoI47hgQ',
    'u8MxOfqkMsg', 'sEcjqbhIZok', 'dgiW5TV5zHs', 'oWvtQ0yzoIg', 'EmLkHyFqTTA',
]


def _bcev_live_playlist_items():
    """One `youtube` item per BCEV Live video, listed OLDEST -> NEWEST.

    Clients are served newest-first (highest playlist_item_order first), so
    reversing the newest-first id list makes playlist position 1 play first.
    """
    return [
        {
            'type': PlaylistItemType.YOUTUBE,
            'url': f'https://www.youtube.com/watch?v={video_id}',
            'title': f'BCEV Live #{position}',
            'thumbnail_url': f'https://i.ytimg.com/vi/{video_id}/hqdefault.jpg',
            'duration_seconds': None,
        }
        for position, video_id in
        reversed(list(enumerate(BCEV_LIVE_VIDEO_IDS, start=1)))
    ]

# station_order values well past real stations so test entries sort last.
# playlist_items are listed OLDEST -> NEWEST (playlist_item_order 1..n);
# clients are served newest-first, so e.g. Media Mix plays
# audio -> video -> youtube_playlist -> youtube from the app's perspective.
SEED_STATIONS = [
    {
        'slug': 'test-media-mix-dev',
        'thumbnail_url': unsplash('1444044205806-38f3ed106c10'),
        'title': 'Test: Media Mix (Dev)',
        'station_type': StationKind.PLAYLIST,
        'station_order': 9001,
        'stream_url': 'https://www.radiocrestin.ro',
        'playlist_items': [
            {
                'type': PlaylistItemType.YOUTUBE,
                'url': YOUTUBE_VIDEO_URL,
                'title': 'YouTube IFrame Player API Demo',
                'thumbnail_url': 'https://i.ytimg.com/vi/M7lc1UVf-VE/hqdefault.jpg',
                'duration_seconds': None,
            },
            {
                'type': PlaylistItemType.YOUTUBE_PLAYLIST,
                'url': YOUTUBE_PLAYLIST_URL,
                'title': 'YouTube IFrame API Docs Demo Playlist',
                'thumbnail_url': unsplash('1476362555312-ab9e108a0b7e'),
                'duration_seconds': None,
            },
            {
                'type': PlaylistItemType.VIDEO,
                'url': BIG_BUCK_BUNNY_MP4,
                'title': 'Big Buck Bunny (720p MP4, 10s)',
                'thumbnail_url': unsplash('1510554310709-f60fc3cf34e6'),
                'duration_seconds': 10,
            },
            {
                'type': PlaylistItemType.AUDIO,
                'url': SOUNDHELIX_MP3,
                'title': 'SoundHelix Song 1 (MP3)',
                'thumbnail_url': unsplash('1596124006538-6d7594009d37'),
                'duration_seconds': 372,
            },
        ],
        'streams': [],
    },
    {
        'slug': 'test-video-hls-mp4-dev',
        'thumbnail_url': unsplash('1475767239063-103c472f2c63'),
        'title': 'Test: Video HLS+MP4 (Dev)',
        'station_type': StationKind.PLAYLIST,
        'station_order': 9002,
        'stream_url': 'https://www.radiocrestin.ro',
        'playlist_items': [
            {
                'type': PlaylistItemType.VIDEO,
                'url': MUX_HLS_VOD,
                'title': 'Big Buck Bunny (HLS VOD, mux test stream)',
                'thumbnail_url': unsplash('1512923927402-a9867a68180e'),
                'duration_seconds': None,
            },
            {
                'type': PlaylistItemType.VIDEO,
                'url': SINTEL_TRAILER_MP4,
                'title': 'Sintel Trailer (MP4)',
                'thumbnail_url': unsplash('1446104838475-bc6508184f08'),
                'duration_seconds': 52,
            },
        ],
        'streams': [],
    },
    {
        'slug': 'test-subtitles-dev',
        'thumbnail_url': unsplash('1552152370-fb05b25ff17d'),
        'title': 'Test: Subtitrări HLS (Dev)',
        'station_type': StationKind.PLAYLIST,
        'station_order': 9005,
        'stream_url': 'https://www.radiocrestin.ro',
        'playlist_items': [
            {
                'type': PlaylistItemType.VIDEO,
                'url': APPLE_BIPBOP_SUBTITLES_HLS,
                'title': 'Bipbop (subtitrări în engleză, fMP4)',
                'thumbnail_url': unsplash('1603661798607-3268d6a5def0'),
                'duration_seconds': None,
            },
            {
                'type': PlaylistItemType.VIDEO,
                'url': APPLE_MULTILANGUAGE_SUBTITLES_HLS,
                'title': 'Apple sample (subtitrări în mai multe limbi)',
                'thumbnail_url': unsplash('1562448610-af579836b14d'),
                'duration_seconds': None,
            },
            {
                'type': PlaylistItemType.VIDEO,
                'url': APPLE_BIPBOP_SUBTITLES_TS_HLS,
                'title': 'Bipbop (subtitrări în engleză, TS)',
                'thumbnail_url': unsplash('1657626625832-2c0851cdaa9b'),
                'duration_seconds': None,
            },
        ],
        'streams': [],
    },
    {
        'slug': 'test-tv-dev',
        'thumbnail_url': unsplash('1534568292380-49954e6859e8'),
        'title': 'Test: TV HLS (Dev)',
        'station_type': StationKind.TV,
        'station_order': 9003,
        'stream_url': TV_TEST_HLS,
        'playlist_items': [],
        'streams': [
            {
                'type': 'HLS',
                'stream_url': TV_TEST_HLS,
                'station_stream_order': 1,
            },
        ],
    },
    {
        'slug': 'test-bcev-live-dev',
        'thumbnail_url': unsplash('1448518340475-e3c680e9b4be'),
        'title': 'Test: BCEV Live (Dev)',
        'station_type': StationKind.PLAYLIST,
        'station_order': 9004,
        'stream_url': 'https://www.radiocrestin.ro',
        'playlist_items': _bcev_live_playlist_items(),
        # Its clips change while a service runs: the apps fetch them again
        # every minute.
        'playlist_refresh_seconds': 60,
        'streams': [],
    },
]


class Command(BaseCommand):
    help = (
        "Seed DEV-ONLY private test stations (playlist/TV media playback QA) "
        "allowlisted to the given device ids. Idempotent: re-running updates "
        "the stations and replaces their playlist items/streams."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--device-id',
            action='append',
            dest='device_ids',
            required=True,
            metavar='ANONYMOUS_ID',
            help='Device id (AppUsers.anonymous_id) to allowlist. Repeat for multiple devices.',
        )
        parser.add_argument(
            '--pictures-dir',
            help='Folder with the Unsplash pictures as photo-<id>.jpg, where '
                 'Unsplash cannot be reached (prod pods). Default: download them.',
        )

    def handle(self, *args, **options):
        device_ids = [d.strip() for d in options['device_ids'] if d and d.strip()]
        if not device_ids:
            self.stderr.write(self.style.ERROR('No non-empty --device-id values given.'))
            return

        users = [self._upsert_app_user(device_id) for device_id in device_ids]
        self.pictures = SeedPictures(
            options.get('pictures_dir'),
            warn=lambda text: self.stderr.write(self.style.WARNING(text)),
        )

        for spec in SEED_STATIONS:
            station, created = self._upsert_station(spec)
            station.visible_to_devices.set(users)
            self._drop_stream_id3_fetcher(station)
            items = self._replace_playlist_items(station, spec['playlist_items'])
            streams = self._replace_streams(station, spec['streams'])
            self.stdout.write(
                f"{'Created' if created else 'Updated'} station "
                f"'{station.title}' (slug={station.slug}, type={station.station_type}): "
                f"{items} playlist item(s), {streams} stream(s)"
            )

        self.stdout.write(self.style.SUCCESS(
            f"Seeded {len(SEED_STATIONS)} private test stations, allowlisted to "
            f"{len(device_ids)} device(s): {', '.join(device_ids)}"
        ))
        self.stdout.write(
            'Fetch them via GET /api/v1/private-stations?device_id=<anonymous_id>'
        )

    def _upsert_app_user(self, device_id):
        """Get or create the AppUsers row for a device id.

        Mirrors DeviceRegistrationView minimally: keyed by anonymous_id, with
        device_first_seen_at stamped exactly once.
        """
        user, created = AppUsers.objects.get_or_create(anonymous_id=device_id)
        if user.device_first_seen_at is None:
            user.device_first_seen_at = timezone.now()
            user.save(update_fields=['device_first_seen_at'])
        self.stdout.write(
            f"{'Created' if created else 'Found'} app user for device id '{device_id}'"
        )
        return user

    def _upsert_station(self, spec):
        """Create or update a seed station by slug (safely re-runnable)."""
        fields = {
            'title': spec['title'],
            'station_type': spec['station_type'],
            'station_order': spec['station_order'],
            'stream_url': spec['stream_url'],
            'thumbnail_url': spec['thumbnail_url'],
            'playlist_refresh_seconds': spec.get('playlist_refresh_seconds'),
            'is_public': False,
            'disabled': False,
            # Keep uptime probes and transcoding pods away from test stations
            'check_uptime': False,
            'transcode_enabled': False,
            'website': 'https://www.radiocrestin.ro',
            'email': 'contact@radiocrestin.ro',
        }
        station, created = Stations.objects.get_or_create(
            slug=spec['slug'], defaults=fields,
        )
        if not created:
            for name, value in fields.items():
                setattr(station, name, value)
            station.save()
        self.pictures.attach(station, spec['thumbnail_url'])
        return station, created

    def _drop_stream_id3_fetcher(self, station):
        """No test station carries song titles in its stream: without this,
        the fetcher every new station gets (`auto_create_stream_id3_fetcher`)
        had prod's workers probe its URL every ~90 s."""
        StationsMetadataFetch.objects.filter(
            station=station,
            station_metadata_fetch_category__slug=STREAM_ID3_SLUG,
        ).delete()

    def _replace_playlist_items(self, station, item_specs):
        """Delete and recreate the station's playlist items in order."""
        station.playlist_items.all().delete()
        for index, item in enumerate(item_specs, start=1):
            playlist_item = StationPlaylistItems.objects.create(
                station=station,
                type=item['type'],
                url=item['url'],
                title=item['title'],
                thumbnail_url=item['thumbnail_url'],
                duration_seconds=item['duration_seconds'],
                playlist_item_order=index,
                enabled=True,
            )
            self.pictures.attach(playlist_item, item['thumbnail_url'])
        return len(item_specs)

    def _replace_streams(self, station, stream_specs):
        """Delete and recreate the station's streams in order."""
        station.station_streams.all().delete()
        for stream in stream_specs:
            StationStreams.objects.create(
                station=station,
                type=stream['type'],
                stream_url=stream['stream_url'],
                station_stream_order=stream['station_stream_order'],
                enabled=True,
            )
        return len(stream_specs)
