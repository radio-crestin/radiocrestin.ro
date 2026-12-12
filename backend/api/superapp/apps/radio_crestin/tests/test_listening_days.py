"""The stations' listening days (services/listening_days.py): how long each report stands, listener-seconds per day,
per hour and per song, plays, the days the history holds whole (the backfill), filling again and the song days'
retention."""

from datetime import date, datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.test import TestCase, override_settings

from ..models import Artists, Songs, StationListeningDay, StationSongDay, StationsNowPlayingHistory
from ..services import listening_days, overview_cache
from ..tasks.update_listening_days import update_listening_days
from .helpers import make_station

BUCHAREST = ZoneInfo('Europe/Bucharest')
DAY = date(2026, 12, 9)
LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}


def at(hour, minute=0, day=DAY):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=BUCHAREST)


def song(name):
    artist, _created = Artists.objects.get_or_create(name='Artist')
    return Songs.objects.create(name=name, artist=artist)


def history(station, timestamp, *, song=None, listeners=None, started=None):
    """A history row; `started` set means a listener-count row repeating its song's start."""
    return StationsNowPlayingHistory.objects.create(
        station=station, timestamp=timestamp, song_started_at=started or timestamp, song=song, listeners=listeners)


@override_settings(CACHES=LOCMEM)
class ListeningDayTests(TestCase):
    def setUp(self):
        cache.clear()
        self.station = make_station('radio-exemplu')
        self.first, self.second = song('Primul'), song('Al doilea')
        self.now = at(12, day=DAY + timedelta(days=1))

    def day(self, day=DAY):
        return StationListeningDay.objects.get(station=self.station, day=day)

    def test_a_count_stands_until_the_next_report(self):
        history(self.station, at(10), song=self.first, listeners=10)
        history(self.station, at(10, 4), song=self.first, listeners=20, started=at(10))  # the count changed
        history(self.station, at(10, 10), song=self.second, listeners=20)
        history(self.station, at(10, 15), song=None, listeners=None)  # the station stopped reporting

        listening_days.fill_day(DAY, self.now)

        day = self.day()
        self.assertEqual(day.listener_seconds, 10 * 240 + 20 * 360 + 20 * 300)
        self.assertEqual(day.reported_seconds, 15 * 60)
        self.assertEqual(day.peak_listeners, 20)
        # The listener-count row repeats its song's start: it is no play of its own. The last row starts a stretch
        # without a known song: a play (starts count, known song or not), not a song.
        self.assertEqual((day.plays, day.songs), (3, 2))
        self.assertEqual(day.listener_seconds_by_hour[10], day.listener_seconds)
        self.assertEqual(sum(day.reported_seconds_by_hour), 15 * 60)

        first = StationSongDay.objects.get(station=self.station, day=DAY, song=self.first)
        self.assertEqual((first.plays, first.listener_seconds, first.reported_seconds), (1, 10 * 240 + 20 * 360, 600))
        second = StationSongDay.objects.get(station=self.station, day=DAY, song=self.second)
        self.assertEqual((second.plays, second.listener_seconds), (1, 20 * 300))

    def test_a_report_stands_at_most_thirty_minutes(self):
        history(self.station, at(8), song=self.first, listeners=4)
        history(self.station, at(11), song=self.second, listeners=6)  # three silent hours before it

        listening_days.fill_day(DAY, self.now)

        day = self.day()
        self.assertEqual(day.listener_seconds, 4 * 1800 + 6 * 1800)
        self.assertEqual(day.reported_seconds, 3600)
        self.assertEqual((day.listener_seconds_by_hour[8], day.listener_seconds_by_hour[11]), (4 * 1800, 6 * 1800))
        self.assertEqual(day.listener_seconds_by_hour[9], 0)

    def test_midnight_splits_the_audience_and_the_song_counts_where_it_started(self):
        history(self.station, at(23, 50, day=DAY - timedelta(days=1)), song=self.first, listeners=3)
        history(self.station, at(0, 10), song=self.second, listeners=5)
        history(self.station, at(23, 55), song=self.first, listeners=7)

        listening_days.fill_day(DAY, self.now)

        day = self.day()
        # 10 minutes of yesterday's report, all of the second's 30, then 5 minutes before the next midnight.
        self.assertEqual(day.listener_seconds, 3 * 600 + 5 * 1800 + 7 * 300)
        self.assertEqual(day.plays, 2)
        self.assertEqual((day.listener_seconds_by_hour[0], day.listener_seconds_by_hour[23]), (3 * 600 + 5 * 1800, 7 * 300))
        first = StationSongDay.objects.get(station=self.station, day=DAY, song=self.first)
        self.assertEqual((first.plays, first.listener_seconds), (1, 3 * 600 + 7 * 300))

    def test_a_station_without_counts_still_has_its_plays(self):
        history(self.station, at(9), song=self.first)
        history(self.station, at(9, 3), song=self.second)

        listening_days.fill_day(DAY, self.now)

        day = self.day()
        self.assertEqual((day.listener_seconds, day.reported_seconds, day.peak_listeners), (0, 0, None))
        self.assertEqual((day.plays, day.songs), (2, 2))

    def test_songs_the_history_lost_still_count_as_plays(self):
        """Before the catalogue's rebuild (9 Dec 2026) every history row lost its song: each start is still a play,
        once per start, and a station without listener counts or known songs still has its day."""
        other = make_station('radio-fara-numar')
        history(self.station, at(9), listeners=4)
        history(self.station, at(9, 2), listeners=6, started=at(9))  # the count changed: the same start
        history(self.station, at(9, 5), song=self.first, listeners=6)
        history(other, at(9))
        history(other, at(9, 4))

        listening_days.fill_day(DAY, self.now)

        self.assertEqual((self.day().plays, self.day().songs), (2, 1))
        self.assertEqual(StationSongDay.objects.get(station=self.station, day=DAY).song, self.first)
        quiet = StationListeningDay.objects.get(station=other, day=DAY)
        self.assertEqual((quiet.plays, quiet.songs, quiet.reported_seconds, quiet.peak_listeners), (2, 0, 0, None))
        self.assertFalse(StationSongDay.objects.filter(station=other).exists())

    def test_the_days_the_history_holds_whole_are_filled_once(self):
        other = make_station('radio-alt')
        history(self.station, at(23, 40, day=DAY - timedelta(days=1)), song=self.first, listeners=2)  # 20 min before
        history(self.station, at(10), song=self.first, listeners=3)
        history(other, at(10, day=DAY + timedelta(days=1)), song=self.second, listeners=1)
        now = at(0, 45, day=DAY + timedelta(days=2))
        version = overview_cache.version(overview_cache.LISTENING)

        # The first day needs the report standing at its midnight: the history starts 20 minutes before it, not 30.
        self.assertEqual(listening_days.fillable_days(now), [DAY + timedelta(days=1)])
        self.assertEqual(listening_days.fill(now), [DAY + timedelta(days=1)])
        self.assertNotEqual(overview_cache.version(overview_cache.LISTENING), version)
        self.assertEqual(list(StationListeningDay.objects.values_list('station__slug', 'day')),
                         [('radio-alt', DAY + timedelta(days=1))])
        # Filled: the next run has nothing to do, until the day is over and half an hour more.
        self.assertEqual(listening_days.fill(now), [])
        self.assertEqual(listening_days.fill(at(0, 29, day=DAY + timedelta(days=3))), [])
        self.assertEqual(listening_days.fill(at(0, 31, day=DAY + timedelta(days=3))), [DAY + timedelta(days=2)])

    def a_day_held_whole(self):
        """The history from the evening before DAY: DAY can be filled from 00:30 the next day."""
        history(self.station, at(23, day=DAY - timedelta(days=1)), song=self.first, listeners=2)
        history(self.station, at(9), song=self.first, listeners=3)
        return at(1, day=DAY + timedelta(days=1))

    def test_filling_again_replaces_the_day(self):
        now = self.a_day_held_whole()
        listening_days.fill(now)
        StationsNowPlayingHistory.objects.filter(timestamp=at(9)).update(listeners=30)

        self.assertEqual(listening_days.fill(now), [])
        self.assertEqual(self.day().peak_listeners, 3)
        self.assertEqual(listening_days.fill(now, again=True), [DAY])
        self.assertEqual(self.day().peak_listeners, 30)
        self.assertEqual(StationSongDay.objects.filter(day=DAY).count(), 1)

    def test_song_days_are_kept_five_weeks(self):
        StationSongDay.objects.create(station=self.station, song=self.first, day=DAY - timedelta(days=36), plays=1)
        StationSongDay.objects.create(station=self.station, song=self.first, day=DAY - timedelta(days=35), plays=1)
        StationListeningDay.objects.create(station=self.station, day=DAY - timedelta(days=400))

        listening_days.fill(at(12))

        self.assertEqual(list(StationSongDay.objects.values_list('day', flat=True)), [DAY - timedelta(days=35)])
        self.assertTrue(StationListeningDay.objects.filter(day=DAY - timedelta(days=400)).exists())

    def test_the_task_fills_the_days(self):
        now = self.a_day_held_whole()
        with patch.object(listening_days.timezone, 'now', return_value=now):
            self.assertEqual(update_listening_days(), ['2026-12-09'])
        self.assertEqual((self.day().plays, self.day().listener_seconds), (1, 3 * 1800))
