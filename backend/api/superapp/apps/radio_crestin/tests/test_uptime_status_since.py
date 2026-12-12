"""Since when a station is up or down (StationsUptime.status_since): the uptime service keeps it while the state stays
(an ordinary report: one UPDATE) and moves it when the state flips (a second UPDATE, and the outage: test_uptime.py);
the admin shows it on the stations list's Down badge, the station's Uptime card and the uptime list (its "Since"
column, its Down tab longest down first)."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from superapp.apps.radio_crestin_scraping.services.uptime_service import UptimeService
from superapp.apps.radio_crestin_scraping.utils.data_types import StationUptimeData

from ..models import Stations, StationsUptime
from ..services import station_health
from .helpers import make_station

UPTIME_LIST = reverse('admin:radio_crestin_stationsuptime_changelist')


def report(station, is_up, at):
    return UptimeService.upsert_station_uptime(station.pk, StationUptimeData(
        timestamp=at, is_up=is_up, latency_ms=100, raw_data={'source': 'ffmpeg_pod', 'reason': 'test'}))


def uptime_of(station):
    return StationsUptime.objects.get(station=station)


class StatusSinceTests(TestCase):
    def setUp(self):
        self.station = make_station('flipping')
        self.start = timezone.now() - timedelta(hours=3)

    def at(self, minutes):
        return self.start + timedelta(minutes=minutes)

    def test_up_down_down_up(self):
        report(self.station, True, self.at(0))  # the first report makes the row
        self.assertEqual(uptime_of(self.station).status_since, self.at(0))
        self.assertEqual(Stations.objects.get(pk=self.station.pk).latest_station_uptime, uptime_of(self.station))

        report(self.station, True, self.at(1))
        self.assertEqual(uptime_of(self.station).status_since, self.at(0))

        report(self.station, False, self.at(2))
        self.assertEqual(uptime_of(self.station).status_since, self.at(2))

        report(self.station, False, self.at(3))
        uptime = uptime_of(self.station)
        self.assertEqual((uptime.is_up, uptime.status_since, uptime.timestamp), (False, self.at(2), self.at(3)))

        report(self.station, True, self.at(4))
        self.assertEqual(uptime_of(self.station).status_since, self.at(4))

    def test_a_row_from_before_the_field_starts_counting_at_its_next_report(self):
        report(self.station, False, self.at(0))
        StationsUptime.objects.filter(station=self.station).update(status_since=None)
        report(self.station, False, self.at(1))
        self.assertEqual(uptime_of(self.station).status_since, self.at(1))

    def test_a_report_is_still_one_query(self):
        report(self.station, True, self.at(0))
        with self.assertNumQueries(1):
            report(self.station, True, self.at(1))

    def test_a_flip_is_two_updates_and_the_outage(self):
        report(self.station, True, self.at(0))
        with CaptureQueriesContext(connection) as queries:
            report(self.station, False, self.at(1))
        statements = [query['sql'].split()[0] for query in queries.captured_queries
                      if 'SAVEPOINT' not in query['sql']]  # the test's own transaction
        self.assertEqual(statements, ['UPDATE', 'UPDATE', 'INSERT'])


class LastedTests(TestCase):
    def test_short_durations(self):
        now = timezone.now()
        cases = [(timedelta(seconds=10), '1 min'), (timedelta(minutes=44, seconds=50), '45 min'),
                 (timedelta(hours=2, minutes=10), '2 h'), (timedelta(days=3, hours=2), '3 days')]
        for ago, words in cases:
            with self.subTest(words=words):
                self.assertEqual(station_health.lasted(now - ago, now), words)
        self.assertEqual(station_health.lasted(None), '')


class AdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        now = timezone.now()
        cls.long_down, cls.short_down, cls.up = make_station('long-down'), make_station('short-down'), make_station('up')
        for station, is_up, since in [(cls.long_down, False, now - timedelta(days=2)),
                                      (cls.short_down, False, now - timedelta(minutes=30)),
                                      (cls.up, True, now - timedelta(days=5))]:
            uptime = StationsUptime.objects.create(station=station, timestamp=now, is_up=is_up, status_since=since,
                                                   raw_data={'source': 'ffmpeg_pod'})
            Stations.objects.filter(pk=station.pk).update(latest_station_uptime=uptime)
        cls.admin = get_user_model().objects.create_superuser(email='admin@example.com', password='x')

    def setUp(self):
        self.client.force_login(self.admin)

    def test_the_down_tab_shows_the_longest_down_first(self):
        response = self.client.get(f'{UPTIME_LIST}?view=down')
        self.assertEqual([row.station_id for row in response.context['cl'].result_list],
                         [self.long_down.pk, self.short_down.pk])

    def test_the_since_column_sorts(self):
        response = self.client.get(UPTIME_LIST)
        self.assertContains(response, 'Since')
        index = response.context['cl'].list_display.index('since_cell')
        ascending = self.client.get(f'{UPTIME_LIST}?o={index}')
        self.assertEqual([row.station_id for row in ascending.context['cl'].result_list],
                         [self.up.pk, self.long_down.pk, self.short_down.pk])

    def test_the_stations_list_says_for_how_long_a_station_is_down(self):
        response = self.client.get(reverse('admin:radio_crestin_stations_changelist'))
        self.assertContains(response, 'Down for 2 days')
        self.assertContains(response, 'Down for 30 min')

    def test_the_station_page_says_since_when(self):
        response = self.client.get(reverse('admin:radio_crestin_stations_change', args=(self.long_down.pk,)))
        self.assertContains(response, 'for 2 days')
        self.assertContains(response, '>Since<')
