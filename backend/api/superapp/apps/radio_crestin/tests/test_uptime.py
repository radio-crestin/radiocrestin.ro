"""The outage log and uptime (services/uptime.py): the uptime service opens an outage when a station's reports go down
and closes it when they come up (only on a flip), and the uptime of a window adds the stations' time down inside it
against the time they were watched: outages across the window's edges, one still open, the log's first day, disabled
stations and stations without a stream check; the staff Overview's cards; what a year keeps."""
from datetime import date, datetime, time, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.db.migrations.recorder import MigrationRecorder
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone, translation

from superapp.apps.admin_portal.ui.dashboard.periods import DAY, HOUR, NO_COMPARISON, PREVIOUS_PERIOD, window_between
from superapp.apps.radio_crestin_scraping.services.uptime_service import UptimeService
from superapp.apps.radio_crestin_scraping.utils.data_types import StationUptimeData

from ..models import Stations, StationOutage, StationsUptime
from .. import uptime_card
from ..overview_widgets import PAGE
from ..services import uptime
from ..services.all_clear import no_outages
from .helpers import make_station

ZONE = timezone.get_default_timezone()
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=ZONE)
LOG_START = datetime(2026, 11, 1, tzinfo=ZONE)
LOCMEM_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(date(2026, 12, day), time(hour, minute), ZONE)


def report(station, is_up, when, reason=''):
    return UptimeService.upsert_station_uptime(station.pk, StationUptimeData(
        timestamp=when, is_up=is_up, latency_ms=100, raw_data={'source': 'ffmpeg_pod', 'reason': reason}))


def watched(slug, *, created=LOG_START - timedelta(days=30), **extra):
    """A station with a stream check (an uptime row), made `created`."""
    station = make_station(slug, **extra)
    row = StationsUptime.objects.create(station=station, timestamp=NOW, is_up=True, status_since=created,
                                        raw_data={})
    Stations.objects.filter(pk=station.pk).update(latest_station_uptime=row, created_at=created)
    return Stations.objects.get(pk=station.pk)


def ids(*stations):
    return [station.pk for station in stations]


def outage(station, started, ended=None):
    return StationOutage.objects.create(station=station, started_at=started, ended_at=ended)


class LogTests(TestCase):
    def setUp(self):
        self.station = make_station('flipping')

    def outages(self):
        return list(StationOutage.objects.filter(station=self.station).values_list('started_at', 'ended_at', 'reason'))

    def test_a_flip_down_opens_an_outage_and_a_flip_up_closes_it(self):
        report(self.station, True, at(1, 10))
        report(self.station, True, at(1, 11))
        self.assertEqual(self.outages(), [])
        report(self.station, False, at(1, 12), reason='ffmpeg exited')
        report(self.station, False, at(1, 13), reason='still')  # the same state: nothing written
        self.assertEqual(self.outages(), [(at(1, 12), None, 'ffmpeg exited')])
        report(self.station, True, at(1, 14))
        report(self.station, True, at(1, 15))
        self.assertEqual(self.outages(), [(at(1, 12), at(1, 14), 'ffmpeg exited')])
        report(self.station, False, at(1, 16))
        self.assertEqual(len(self.outages()), 2)

    def test_a_station_down_on_its_first_report_opens_one(self):
        report(self.station, False, at(1, 10))
        self.assertEqual(self.outages(), [(at(1, 10), None, '')])

    def test_one_open_outage_a_station(self):
        uptime.went_down(self.station.pk, at(1, 10))
        uptime.went_down(self.station.pk, at(1, 11))
        self.assertEqual(self.outages(), [(at(1, 10), None, '')])

    def test_a_year_is_kept(self):
        old = outage(self.station, NOW - timedelta(days=400), NOW - timedelta(days=366))
        recent = outage(self.station, NOW - timedelta(days=200), NOW - timedelta(days=199))
        open_one = outage(make_station('down'), NOW - timedelta(days=400))
        self.assertEqual(uptime.forget_old(NOW), 1)
        self.assertEqual(set(StationOutage.objects.values_list('pk', flat=True)), {recent.pk, open_one.pk})
        self.assertFalse(StationOutage.objects.filter(pk=old.pk).exists())

    def test_the_log_begins_when_its_table_was_made(self):
        uptime.log_started.cache_clear()
        self.addCleanup(uptime.log_started.cache_clear)
        applied = MigrationRecorder.Migration.objects.get(app='radio_crestin', name='0096_station_outages').applied
        self.assertEqual(uptime.log_started(), applied)


@override_settings(CACHES=LOCMEM_CACHE)  # the cache versions are this process's own (parallel tests flip stations too)
@patch.object(uptime, 'log_started', return_value=LOG_START)
class UptimeTests(TestCase):
    def setUp(self):
        cache.clear()
        self.one, self.two = watched('one'), watched('two')

    def week(self, compare=NO_COMPARISON):
        return window_between(date(2026, 12, 3), date(2026, 12, 9), DAY, compare, now=NOW)

    def test_outages_across_the_windows_edges(self, _log):
        outage(self.one, at(2, 22), at(3, 2))  # 2 h inside: from the window's first midnight
        outage(self.two, at(9, 23), at(10, 1))  # 1 h inside: until its last midnight
        outage(self.one, at(10, 11))  # after the window, still open
        found = uptime.uptime(ids(self.one, self.two), self.week(), NOW)
        # Two stations watched 7 days: 336 h, 3 of them down.
        self.assertEqual(found.value, round(100 * (1 - 3 / 336), 2))
        percent = dict(found.points)  # each day: two stations, 48 station-hours
        self.assertEqual((percent[at(3, 0)], percent[at(9, 0)], percent[at(5, 0)]),
                         (round(100 * (1 - 2 / 48), 2), round(100 * (1 - 1 / 48), 2), 100.0))
        self.assertEqual(found.outages, 2)
        self.assertIsNone(found.measured_since)  # the log began before the window

    def test_an_outage_still_open_runs_until_now(self, _log):
        outage(self.one, at(10, 11))
        today = window_between(date(2026, 12, 10), date(2026, 12, 10), HOUR, PREVIOUS_PERIOD, now=NOW)
        outage(self.two, at(9, 23), at(10, 1))  # yesterday after noon: not in the half day compared with
        found = uptime.uptime(ids(self.one, self.two), today, NOW)
        # Today until noon: 24 station-hours, the open outage 1 h of them and the night's 1 h.
        self.assertEqual(found.value, round(100 * (1 - 2 / 24), 2))
        percent = dict(found.points)  # each hour: two stations, 2 station-hours
        self.assertEqual((percent[at(10, 11)], percent[at(10, 0)], percent[at(10, 3)]), (50.0, 50.0, 100.0))
        self.assertIsNone(percent.get(at(10, 12)))  # the chart stops at now
        self.assertEqual(found.previous, 100.0)  # yesterday until noon: no outage yet

    def test_the_logs_first_day_and_the_days_before_it(self, log):
        log.return_value = at(5, 0)
        outage(self.one, at(5, 6), at(5, 12))
        found = uptime.uptime(ids(self.one), self.week(PREVIOUS_PERIOD), NOW)
        self.assertEqual(found.value, round(100 * (1 - 6 / (5 * 24)), 2))  # watched 5 of the 7 days
        percent = dict(found.points)
        self.assertEqual((percent[at(3, 0)], percent[at(4, 0)], percent[at(5, 0)]), (None, None, 75.0))
        self.assertEqual(found.measured_since, at(5, 0))  # the card says from when
        self.assertIsNone(found.previous)  # the week before: nothing recorded
        log.return_value = at(1, 23)  # the log covers only the last hour of the week before: no comparison yet
        cache.clear()
        self.assertEqual(uptime.uptime(ids(self.one), self.week(PREVIOUS_PERIOD), NOW).compare_points, [])
        before = window_between(date(2026, 11, 1), date(2026, 11, 7), DAY, NO_COMPARISON, now=NOW)
        log.return_value = at(9, 0)
        self.assertTrue(uptime.uptime(ids(self.one), before, NOW).empty)

    def test_only_enabled_stations_with_a_stream_check_count(self, _log):
        disabled = watched('off', disabled=True)
        unchecked = make_station('unchecked')
        outage(disabled, at(4, 0), at(5, 0))
        outage(unchecked, at(4, 0), at(5, 0))
        self.assertEqual(uptime.uptime(ids(self.one, disabled, unchecked), self.week(), NOW).value, 100.0)
        self.assertEqual([row.pk for row in uptime.per_station(None, *self.week().buckets()[:2], NOW)],
                         [self.one.pk, self.two.pk])

    def test_a_station_made_during_the_window_is_watched_from_then(self, _log):
        late = watched('late', created=at(8, 0))
        outage(late, at(8, 0), at(8, 12))
        self.assertEqual(uptime.uptime(ids(late), self.week(), NOW).value, 75.0)  # 12 h down of 48

    def test_each_station_and_the_longest_down(self, _log):
        outage(self.one, at(4, 0), at(4, 1))
        outage(self.two, at(4, 0), at(4, 3))
        outage(self.two, at(9, 23))  # still down: 1 h of it inside the window
        rows = uptime.most_down(ids(self.one, self.two), self.week(), NOW)
        self.assertEqual([(row.pk, row.down_seconds, row.outages, row.down_now) for row in rows],
                         [(self.two.pk, 4 * 3600, 2, True), (self.one.pk, 3600, 1, False)])
        self.assertEqual(rows.total, 2)
        self.assertEqual(list(rows)[0].down_for, '4 h')

    def test_queries_do_not_grow_with_outages_or_stations(self, _log):
        outage(self.one, at(4, 0), at(4, 1))
        with CaptureQueriesContext(connection) as few:
            uptime.uptime(None, self.week(PREVIOUS_PERIOD), NOW)
        cache.clear()
        for index in range(20):
            station = watched(f'more-{index}')
            for day in range(3, 9):
                outage(station, at(day, 1), at(day, 2))
        with CaptureQueriesContext(connection) as many:
            found = uptime.uptime(None, self.week(PREVIOUS_PERIOD), NOW)
        self.assertEqual((len(few), len(many)), (1, 1))
        self.assertEqual(found.outages, 1 + 20 * 6)

    def test_kept_a_minute_and_left_behind_by_a_flip(self, _log):
        self.assertEqual(uptime.uptime(ids(self.one), self.week(), NOW).value, 100.0)
        StationOutage.objects.create(station=self.one, started_at=at(4, 0), ended_at=at(4, 12))
        self.assertEqual(uptime.uptime(ids(self.one), self.week(), NOW).value, 100.0)  # kept
        uptime.went_down(self.two.pk, at(10, 11))  # any flip moves the version
        self.assertLess(uptime.uptime(ids(self.one), self.week(), NOW).value, 100.0)


@override_settings(CACHES=LOCMEM_CACHE)
@patch.object(uptime, 'log_started', return_value=LOG_START)
class OverviewTests(TestCase):
    def setUp(self):
        cache.clear()
        self.staff = get_user_model().objects.create_superuser(email='admin@example.com', password='x')
        get_user_model().objects.filter(pk=self.staff.pk).update(email_verified=timezone.now())
        self.client.force_login(self.staff)
        self.station = watched('one')

    def widget(self, slug, **params):
        return self.client.get(reverse('admin:ui_dashboard_widget', args=(PAGE, slug)), params,
                               HTTP_HX_REQUEST='true')

    def test_the_uptime_cards(self, _log):
        today = timezone.localdate()
        outage(self.station, timezone.now() - timedelta(hours=2), timezone.now() - timedelta(hours=1))
        params = {'start': (today - timedelta(days=6)).isoformat(), 'end': today.isoformat()}
        card = self.widget('uptime', **params)
        self.assertEqual(card.status_code, 200)
        self.assertLess(card.context['data'].value, 100)
        listed = self.widget('most_downtime', **params)
        self.assertContains(listed, 'one')
        self.assertContains(listed, '1 h')

    def test_nothing_recorded_says_so(self, log):
        log.return_value = timezone.now() + timedelta(days=1)
        self.assertContains(self.widget('uptime'), 'No uptime data for these dates: uptime is measured from')

    def test_the_logs_first_day_is_a_dot_from_when_it_is_measured(self, log):
        """Production's first day: no outage recorded, measured since this morning. The card draws today at 100 %
        (the live dot) and says from when; the days before are gaps, not 100 % or 0 %."""
        midnight = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
        log.return_value = max(timezone.now() - timedelta(hours=1), midnight)  # before 01:00, an hour ago is yesterday
        today = timezone.localdate()
        card = self.widget('uptime', start=(today - timedelta(days=6)).isoformat(), end=today.isoformat())
        self.assertEqual(card.context['data'].value, 100.0)
        self.assertEqual([value for _bucket, value in card.context['data'].points][-2:], [None, 100.0])
        self.assertContains(card, 'Measured since')
        self.assertContains(card, 'data-caption')
        self.assertNotContains(card, 'el-chart-ph')

    def test_the_dates_it_is_measured_from_read_as_the_language_writes_them(self, log):
        """Romanian months are lowercase ("12 dec", never "12 Dec"): staff and owners, days and hours, the empty
        card and the all-clear."""
        began = timezone.localtime().replace(month=12, day=9, hour=13, minute=47)  # this year: shown without it
        log.return_value = began
        with translation.override('ro'):
            texts = [uptime_card.measured_since(began, DAY), uptime_card.measured_since(began, HOUR),
                     str(uptime_card.EMPTY_TEXT), no_outages(3, began).title]
        self.assertEqual(texts, ['Măsurat din 9 dec', 'Măsurat de la 9 dec, 13:47',
                                 f'Nu există date despre disponibilitate pentru aceste zile: o măsurăm din 9 dec '
                                 f'{began.year}.', 'Nicio întrerupere din 9 dec'])

    def test_no_outage_is_good_news(self, log):
        log.return_value = timezone.now() - timedelta(hours=1)
        listed = self.widget('most_downtime')
        self.assertContains(listed, 'data-all-clear')
        self.assertContains(listed, 'No outages since')
        self.assertContains(listed, 'The station stayed on air.')
        log.return_value = LOG_START  # measured over all the window
        cache.clear()
        self.assertContains(self.widget('most_downtime'), 'No outages in this period')
