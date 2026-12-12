"""hls_stream_url and hls_dvr_stream_url name our live-streaming pod's playlists only for a station that has one
(Stations.has_live_pod): a private station's, which no pod serves, answered 404 on allowlisted devices."""
from django.core.cache import cache
from django.test import TestCase, override_settings

from ..graphql.rest_endpoints import rounded_timestamp
from ..models import AppUsers
from .helpers import make_station

LOCMEM_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
DEVICE_ID = 'hls-urls-test-device'


@override_settings(CACHES=LOCMEM_CACHE,
                   DEBUG_TOOLBAR_CONFIG={"SHOW_TOOLBAR_CALLBACK": lambda request: False})
class HlsStreamUrlTests(TestCase):
    def setUp(self):
        cache.clear()
        make_station('public-radio')
        make_station('untranscoded-radio', transcode_enabled=False)
        private = make_station('private-radio', is_public=False)
        private.visible_to_devices.add(AppUsers.objects.create(anonymous_id=DEVICE_ID))

    def urls(self, path, **params):
        response = self.client.get(path, params)
        self.assertEqual(response.status_code, 200)
        return {s['slug']: (s['hls_stream_url'], s['hls_dvr_stream_url']) for s in response.json()['data']['stations']}

    def test_a_public_transcoded_station_names_its_pods_playlists(self):
        urls = self.urls('/api/v1/stations', timestamp=rounded_timestamp())
        self.assertEqual(urls['public-radio'], ('https://live.radiocrestin.ro/hls/public-radio/index.m3u8',
                                                'https://live.radiocrestin.ro/hls/public-radio/dvr.m3u8'))
        self.assertEqual(urls['untranscoded-radio'], (None, None))

    def test_a_private_station_names_none(self):
        urls = self.urls('/api/v1/private-stations', device_id=DEVICE_ID, timestamp=rounded_timestamp(60))
        self.assertEqual(urls, {'private-radio': (None, None)})
