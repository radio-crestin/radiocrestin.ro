"""The two ways a station is heard, checked apart (radio_crestin_scraping services/stream_checks.py): its own stream
and, with a live-streaming pod, our HLS of it at the pod's /health, never a playlist with a listener's session id. The
station's page shows a row for each; the overall state the apps read stays the uptime report's."""
from datetime import timedelta
from unittest.mock import Mock, patch

import requests
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from superapp.apps.radio_crestin_scraping.scrapers.uptime import UptimeScraper
from superapp.apps.radio_crestin_scraping.services import stream_checks
from superapp.apps.radio_crestin_scraping.tasks.uptime_tasks import check_station_streams

from ..admin import station_display as show
from ..models import Stations, StationsUptime, StationStreamCheck, StreamCheckKind
from .helpers import make_station

OWN, HLS = StreamCheckKind.OWN, StreamCheckKind.HLS
WORKS = {'success': True, 'status_code': 200}


def answer(status, text=''):
    return Mock(status_code=status, text=text)


def run(stations=None, own=WORKS, hls=None, now=None):
    """Checks the stations (every one unless given) with these answers; the health address asked for."""
    get = Mock(side_effect=hls) if isinstance(hls, Exception) else Mock(return_value=hls or answer(200, 'ok'))
    with patch.object(UptimeScraper, '_check_stream_response', return_value=own), \
            patch.object(stream_checks.requests, 'get', get):
        stream_checks.check(Stations.objects.all() if stations is None else stations, now)
    return [call.args[0] for call in get.call_args_list]


def pod_says(station, is_up, reason='ffmpeg producing segments', at=None):
    row = StationsUptime.objects.create(station=station, timestamp=at or timezone.now(), is_up=is_up, latency_ms=9,
                                        status_since=timezone.now() - timedelta(hours=1),
                                        raw_data={'source': 'ffmpeg_pod', 'reason': reason})
    Stations.objects.filter(pk=station.pk).update(latest_station_uptime=row)


def shown(station):
    return {kind: check.key for kind, check in show.stream_checks(Stations.objects.get(pk=station.pk)).items()}


class CheckTests(TestCase):
    def setUp(self):
        self.station = make_station('radio-unu', transcode_enabled=True)

    def row(self, kind):
        return StationStreamCheck.objects.get(station=self.station, kind=kind)

    def test_each_stream_is_checked_apart(self):
        self.assertEqual(run(hls=answer(503, 'aac segments stale (45s old, max 30s)')),
                         ['https://live.radiocrestin.ro/radio-unu/health'])
        self.assertTrue(self.row(OWN).is_up)
        self.assertFalse(self.row(HLS).is_up)
        self.assertEqual(self.row(HLS).problem, 'aac segments stale (45s old, max 30s)')

    def test_an_http_error_or_no_answer_is_down(self):
        run(own={'success': True, 'status_code': 404}, hls=answer(404, '<html>not found</html>'))
        self.assertEqual([self.row(OWN).problem, self.row(HLS).problem], ['HTTP 404', 'HTTP 404'])
        run(own={'success': False, 'error': 'Request timeout after 3.0s'}, hls=requests.exceptions.ConnectTimeout('x' * 500))
        self.assertEqual(self.row(OWN).problem, 'Request timeout after 3.0s')
        self.assertEqual(len(self.row(HLS).problem), 200)

    def test_since_moves_only_when_the_state_flips(self):
        first = timezone.now() - timedelta(minutes=20)
        run(now=first)
        run(now=first + timedelta(minutes=5))
        self.assertEqual((self.row(OWN).status_since, self.row(OWN).checked_at), (first, first + timedelta(minutes=5)))
        run(own={'success': False, 'error': 'x'}, now=first + timedelta(minutes=10))
        self.assertEqual(self.row(OWN).status_since, first + timedelta(minutes=10))
        self.assertEqual(self.row(HLS).status_since, first)

    def test_only_what_applies_is_checked_and_the_rest_forgotten(self):
        run()
        Stations.objects.update(transcode_enabled=False)
        self.assertEqual(run(), [])  # no pod: nothing of ours to ask
        self.assertEqual(list(StationStreamCheck.objects.values_list('kind', flat=True)), [OWN])
        Stations.objects.update(check_uptime=False)
        run()
        self.assertFalse(StationStreamCheck.objects.exists())

    def test_the_overall_state_is_left_alone(self):
        pod_says(self.station, True)
        run(own={'success': False, 'error': 'x'})
        self.assertTrue(StationsUptime.objects.get(station=self.station).is_up)

    def test_the_task_checks_one_station_or_all_but_disabled_ones(self):
        make_station('radio-doi')
        make_station('oprit', disabled=True)
        with patch.object(stream_checks, 'check', side_effect=lambda stations: len(stations)):
            self.assertEqual(check_station_streams()['checked'], 2)
            self.assertEqual(check_station_streams(self.station.pk)['checked'], 1)

    def test_a_run_asks_the_database_the_same_for_any_number_of_stations(self):
        for index in range(5):
            make_station(f'alt-{index}', transcode_enabled=True)
        with self.assertNumQueries(3):  # the stations, their checks, one upsert
            run()


class ShownTests(TestCase):
    def setUp(self):
        self.station = make_station('radio-unu', transcode_enabled=True)

    def test_before_the_first_check_the_uptime_report_stands_for_its_own_stream(self):
        self.assertEqual(shown(self.station), {OWN: show.NOT_CHECKED, HLS: show.NOT_CHECKED})
        pod_says(self.station, True)
        self.assertEqual(shown(self.station), {OWN: show.NOT_CHECKED, HLS: show.UP})

    def test_a_pod_down_is_our_hls_down_only(self):
        run()
        pod_says(self.station, False, 'aac segments stale (90s old, max 30s)')
        self.assertEqual(shown(self.station), {OWN: show.UP, HLS: show.DOWN})

    def test_silence_from_the_station_is_both_down(self):
        run()
        pod_says(self.station, False, 'ffmpeg producing segments; source silent (90s)')
        self.assertEqual(shown(self.station), {OWN: show.DOWN, HLS: show.DOWN})

    def test_an_old_check_no_pod_and_a_disabled_station(self):
        run(now=timezone.now() - timedelta(minutes=30))
        self.assertEqual(shown(self.station), {OWN: show.NOT_REPORTING, HLS: show.NOT_REPORTING})
        Stations.objects.update(transcode_enabled=False)
        self.assertEqual(shown(self.station), {OWN: show.NOT_REPORTING})
        Stations.objects.update(disabled=True)
        self.assertEqual(shown(self.station), {OWN: show.DISABLED})

    def test_staff_see_both_and_what_is_wrong(self):
        self.client.force_login(get_user_model().objects.create_superuser(email='echipa@exemplu.test', password='x'))
        run(hls=answer(503, 'no aac segments on disk'))
        page = self.client.get(reverse('admin:radio_crestin_stations_change', args=(self.station.pk,)))
        html = page.content.decode()
        listening = html[html.index('id="ui-listening"'):]
        self.assertIn('<dt>The station&#x27;s stream</dt>', listening)
        self.assertIn('<dt>Radio Creștin (HLS)</dt>', listening)
        self.assertIn('no aac segments on disk', listening)
