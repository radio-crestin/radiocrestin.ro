"""hls_stream_url and hls_dvr_stream_url name our live-streaming pod's playlists only for a station that has one
(Stations.has_live_pod): a private station's, which no pod serves, answered 404 on allowlisted devices."""
from django.core.cache import cache
from django.test import TestCase, override_settings

from ..graphql.rest_endpoints import rounded_timestamp
from ..models import AppUsers, Stations, StationStreams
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

    def streams(self, path, **params):
        response = self.client.get(path, params)
        self.assertEqual(response.status_code, 200)
        return {s['slug']: [stream['stream_url'] for stream in s['station_streams']]
                for s in response.json()['data']['stations']}

    def add_streams(self, slug):
        """An editor's streams: our two HLS addresses, then another host's HLS and the station's own stream."""
        station = Stations.objects.get(slug=slug)
        urls = [f'https://hls.radiocrestin.ro/hls/{slug}/index.m3u8',
                f'https://live.radiocrestin.ro/hls/{slug}/index.m3u8',
                f'https://tv.example/{slug}.m3u8', f'https://example.com/{slug}.mp3']
        for order, url in enumerate(urls):
            StationStreams.objects.create(station=station, stream_url=url, order=order, station_stream_order=order,
                                          type='direct_stream' if url.endswith('.mp3') else 'HLS')
        return urls

    def test_station_streams_leave_out_our_hls_without_a_pod(self):
        """radio-flacara-rusaliilor: transcoding off, its HLS stream still enabled, and the apps tried its 404 first."""
        with_pod, without = self.add_streams('public-radio'), self.add_streams('untranscoded-radio')
        streams = self.streams('/api/v1/stations', timestamp=rounded_timestamp())
        self.assertEqual(streams['public-radio'], with_pod)
        self.assertEqual(streams['untranscoded-radio'], without[2:])

    def test_a_private_stations_streams_leave_out_our_hls(self):
        private = self.add_streams('private-radio')
        streams = self.streams('/api/v1/private-stations', device_id=DEVICE_ID, timestamp=rounded_timestamp(60))
        self.assertEqual(streams, {'private-radio': private[2:]})

    def test_playable_agrees_with_has_live_pod(self):
        make_station('disabled-radio', disabled=True)
        make_station('nowhere-radio')
        Stations.objects.filter(slug='nowhere-radio').update(platforms=[])
        for station in Stations.objects.all():
            self.add_streams(station.slug)
            with self.subTest(station=station.slug):
                self.assertEqual(station.station_streams.playable().count(), 4 if station.has_live_pod else 2)
