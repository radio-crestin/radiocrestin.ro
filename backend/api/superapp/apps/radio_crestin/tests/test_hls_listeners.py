"""Radio Creștin's own listeners over time (services/hls_listeners.py, services/listening_days.py): each minute's
count recorded in one insert (also 0), kept as long as the now-playing history, and rolled up per station and day
beside the servers' counts: listener and recorded seconds, by hour, the HLS peak and both at once; a day not
recorded stays a gap."""

from datetime import date, datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from ..models import HlsListenerMinute, ListeningSessions, StationListeningDay, StationsNowPlayingHistory
from ..services import hls_listeners, listening_days
from ..tasks.record_hls_listeners import record_hls_listeners
from .helpers import make_station

BUCHAREST = ZoneInfo('Europe/Bucharest')
DAY = date(2026, 12, 9)
LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}


def at(hour, minute=0, second=0, day=DAY):
    return datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=BUCHAREST)


def listening(station, count, now, *, idle_seconds=10):
    for index in range(count):
        ListeningSessions.objects.create(station=station, anonymous_session_id=f'{station.slug}-{index}-{idle_seconds}',
                                         start_time=now - timedelta(minutes=30),
                                         last_activity=now - timedelta(seconds=idle_seconds), is_active=True)


def streamed(minute, by_station=None):
    """A recorded minute: the stations' listeners ({station pk: listeners}) and the total."""
    by_station = by_station or {}
    rows = [HlsListenerMinute(minute=minute, station_id=pk, listeners=n) for pk, n in by_station.items() if n]
    rows.append(HlsListenerMinute(minute=minute, listeners=sum(by_station.values())))
    HlsListenerMinute.objects.bulk_create(rows)


@override_settings(CACHES=LOCMEM)
class RecordingTests(TestCase):
    def setUp(self):
        self.one, self.two = make_station('unu'), make_station('doi')
        self.now = at(10, 15, 42)

    def rows(self):
        return sorted((row.station_id or 0, row.listeners) for row in HlsListenerMinute.objects.all())

    def test_a_minute_is_one_aggregate_query_and_one_insert(self):  # and whether it is recorded yet
        listening(self.one, 3, self.now)
        listening(self.two, 1, self.now)
        listening(self.two, 2, self.now, idle_seconds=120)  # gone quiet: not listening now
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(hls_listeners.record(self.now), 4)
        self.assertEqual(len(queries), 3)
        self.assertEqual(self.rows(), [(0, 4), (self.one.pk, 3), (self.two.pk, 1)])
        self.assertEqual({row.minute for row in HlsListenerMinute.objects.all()}, {at(10, 15)})

    def test_nobody_listening_is_recorded_as_zero_and_a_second_run_keeps_the_first(self):
        hls_listeners.record(self.now)
        listening(self.one, 5, self.now)
        self.assertIsNone(hls_listeners.record(self.now + timedelta(seconds=10)))  # the same minute
        self.assertEqual(self.rows(), [(0, 0)])

    def test_kept_as_long_as_the_history(self):
        streamed(self.now - timedelta(days=8), {self.one.pk: 2})
        streamed(self.now - timedelta(days=6), {self.one.pk: 2})
        with patch.dict('os.environ', {'NOW_PLAYING_HISTORY_RETENTION_DAYS': '7'}):
            self.assertEqual(hls_listeners.forget_old(self.now), 2)
        self.assertEqual(HlsListenerMinute.objects.count(), 2)

    def test_the_task_runs_each_minute(self):
        listening(self.one, 2, self.now)
        with patch.object(hls_listeners.timezone, 'now', return_value=self.now):
            self.assertEqual(record_hls_listeners(), 2)
        schedule = settings.CELERY_BEAT_SCHEDULE.get('record-hls-listeners')
        if schedule is not None:  # SETUP_SCHEDULED_TASKS on
            self.assertEqual(schedule['task'], 'superapp.apps.radio_crestin.tasks.record_hls_listeners.'
                                               'record_hls_listeners')


@override_settings(CACHES=LOCMEM)
class RollUpTests(TestCase):
    def setUp(self):
        cache.clear()
        self.one, self.quiet = make_station('unu'), make_station('liniste')
        self.off = make_station('oprita', disabled=True)
        self.now = at(12, day=DAY + timedelta(days=1))

    def day(self, station, day=DAY):
        return StationListeningDay.objects.get(station=station, day=day)

    def test_a_day_with_hls_listeners_beside_the_servers_counts(self):
        StationsNowPlayingHistory.objects.create(station=self.one, timestamp=at(8, 50), song_started_at=at(8, 50),
                                                 listeners=10)  # stands until 9:20
        streamed(at(9, 0), {self.one.pk: 3})
        streamed(at(9, 1), {self.one.pk: 5})
        streamed(at(9, 2))  # recorded, nobody listening
        streamed(at(10, 0), {self.one.pk: 2})
        with CaptureQueriesContext(connection) as queries:
            listening_days.fill_day(DAY, self.now)
        self.assertLessEqual(len(queries), 8)

        one = self.day(self.one)
        self.assertEqual((one.hls_listener_seconds, one.hls_recorded_seconds), ((3 + 5 + 2) * 60, 4 * 60))
        self.assertEqual((one.hls_peak_listeners, one.peak_listeners, one.total_peak_listeners), (5, 10, 15))
        self.assertEqual((one.hls_listener_seconds_by_hour[9], one.hls_listener_seconds_by_hour[10]), (480, 120))
        self.assertEqual((one.hls_recorded_seconds_by_hour[9], one.hls_recorded_seconds_by_hour[10]), (180, 60))
        self.assertEqual(one.listener_seconds, 10 * 30 * 60)  # the servers' count, apart
        # A recorded day: every enabled station has its numbers, 0 when nobody listened; a disabled one none.
        quiet = self.day(self.quiet)
        self.assertEqual((quiet.hls_listener_seconds, quiet.hls_recorded_seconds, quiet.hls_peak_listeners,
                          quiet.total_peak_listeners), (0, 240, 0, 0))
        self.assertFalse(StationListeningDay.objects.filter(station=self.off).exists())

    def test_a_day_before_the_recording_is_a_gap(self):
        StationsNowPlayingHistory.objects.create(station=self.one, timestamp=at(9), song_started_at=at(9),
                                                 listeners=4)
        listening_days.fill_day(DAY, self.now)
        one = self.day(self.one)
        self.assertEqual((one.hls_recorded_seconds, one.hls_peak_listeners, one.total_peak_listeners), (0, None, 4))
        self.assertFalse(StationListeningDay.objects.filter(station=self.quiet).exists())

    def test_the_hourly_fill_drops_minutes_older_than_the_history(self):
        streamed(self.now - timedelta(days=9), {self.one.pk: 1})
        with patch.dict('os.environ', {'NOW_PLAYING_HISTORY_RETENTION_DAYS': '7'}):
            listening_days.fill(self.now)
        self.assertFalse(HlsListenerMinute.objects.exists())
