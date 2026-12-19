"""playlist_refresh_seconds reaches the apps: GraphQL, /api/v1/stations,
/api/v1/private-stations and /api/v1/station-playlist; empty by default."""
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings

from ..graphql.rest_endpoints import rounded_timestamp
from ..models import AppUsers, StationKind
from .helpers import make_station

LOCMEM_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
DEVICE_ID = 'refresh-test-device'


@override_settings(CACHES=LOCMEM_CACHE,
                   DEBUG_TOOLBAR_CONFIG={"SHOW_TOOLBAR_CALLBACK": lambda request: False})
class PlaylistRefreshApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.live = make_station('live-clips', station_type=StationKind.PLAYLIST,
                                 playlist_refresh_seconds=60)
        self.plain = make_station('plain-radio')

    def refresh_by_slug(self, stations):
        return {s['slug']: s['playlist_refresh_seconds'] for s in stations}

    def get_stations(self, path, **params):
        response = self.client.get(path, params)
        self.assertEqual(response.status_code, 200)
        return response.json()['data']['stations']

    def test_graphql_exposes_the_refresh_empty_by_default(self):
        response = self.client.get('/graphql', {'query': '{ stations { slug playlist_refresh_seconds } }'})
        stations = response.json()['data']['stations']
        self.assertEqual(self.refresh_by_slug(stations), {'live-clips': 60, 'plain-radio': None})

    def test_rest_stations_exposes_the_refresh(self):
        stations = self.get_stations('/api/v1/stations', timestamp=rounded_timestamp())
        self.assertEqual(self.refresh_by_slug(stations), {'live-clips': 60, 'plain-radio': None})

    def test_private_stations_expose_the_refresh(self):
        self.live.is_public = False
        self.live.save()
        self.live.visible_to_devices.add(AppUsers.objects.create(anonymous_id=DEVICE_ID))
        stations = self.get_stations('/api/v1/private-stations', device_id=DEVICE_ID,
                                     timestamp=rounded_timestamp(60))
        self.assertEqual(self.refresh_by_slug(stations), {'live-clips': 60})

    def test_station_playlist_exposes_the_refresh(self):
        stations = self.get_stations('/api/v1/station-playlist', station_slug='live-clips',
                                     timestamp=rounded_timestamp(5))
        self.assertEqual(self.refresh_by_slug(stations), {'live-clips': 60})

    def test_a_refresh_under_five_seconds_is_refused(self):
        self.live.playlist_refresh_seconds = 2
        with self.assertRaises(ValidationError) as raised:
            self.live.full_clean()
        self.assertIn('playlist_refresh_seconds', raised.exception.message_dict)
