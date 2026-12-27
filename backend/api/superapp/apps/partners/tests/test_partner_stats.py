"""A station owner's numbers in the admin: the services (services/stats.py) over the dashboard's dates, its home
(views/home.py, dashboard_widgets.py) and "Songs" (admin/partner_songs.py): its own stations only (another's is a
404, staff get 403, a producer has none), verified reviews without anything about the reviewer, empty states, and
queries that don't grow with days, stations, songs or reviews."""
from datetime import datetime, time, timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.db import connection
from django.http import Http404
from django.test import RequestFactory, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from superapp.apps.admin_portal.ui.dashboard.periods import DAY, HOUR, NO_COMPARISON, PREVIOUS_PERIOD, window_between
from superapp.apps.radio_crestin.models import (
    Artists, Reviews, Songs, StationListeningDay, StationOutage, Stations, StationsNowPlaying, StationSongDay,
    StationsUptime,
)
from superapp.apps.radio_crestin.overview_widgets import PAGE as OVERVIEW
from superapp.apps.radio_crestin.services import listening_days, overview_cache, uptime

from ..dashboard_widgets import DEFAULTS, EMPTY_TEXTS, PAGE
from ..models import PartnerAccount
from ..services import stats
from .helpers import producer_agreement, station_agreement
from .test_partner_admin import PartnerAdminTestCase

HOURS = listening_days.HOURS
TODAY = timezone.localdate()
NOW = timezone.now()
LOCMEM_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}


def listening_day(station, day, *, average=10, reported_hours=24, peak=None, plays=100, hour=9, hls=None,
                  hls_hour=None, total_peak=None):
    """A filled day: `average` listeners for `reported_hours`, all counted at `hour` of the day; with `hls`, that
    many HLS listeners on average over the whole day recorded (all at `hls_hour` of the day, `hour` by default)."""
    reported = reported_hours * 3600
    by_hour = [0] * HOURS
    by_hour[hour] = reported
    recorded, hls_by_hour = [0] * HOURS, [0] * HOURS
    if hls is not None:
        recorded = [3600] * HOURS
        hls_by_hour[hour if hls_hour is None else hls_hour] = hls * 24 * 3600
    return StationListeningDay.objects.create(
        station=station, day=day, listener_seconds=average * reported, reported_seconds=reported,
        peak_listeners=peak if peak is not None else (average * 2 if reported else None), plays=plays, songs=plays // 2,
        listener_seconds_by_hour=[value * average for value in by_hour], reported_seconds_by_hour=by_hour,
        hls_listener_seconds=sum(hls_by_hour), hls_recorded_seconds=sum(recorded),
        hls_listener_seconds_by_hour=hls_by_hour, hls_recorded_seconds_by_hour=recorded,
        hls_peak_listeners=None if hls is None else hls * 2, total_peak_listeners=total_peak,
    )


def rollups_from(station, days_ago=30):
    """The roll-ups' first and last days (another station's): every day between them is filled."""
    listening_day(station, TODAY - timedelta(days=days_ago), average=9)
    listening_day(station, TODAY - timedelta(days=1), average=9)


def played(station, name, *, day, plays=1, average=None, artist='Corul Exemplu'):
    artist = Artists.objects.get_or_create(name=artist)[0] if artist else None
    song = Songs.objects.filter(name=name, artist=artist).first() or Songs.objects.create(
        name=name, artist=artist, thumbnail_url=f'https://exemplu.test/{len(name)}.jpg')
    seconds = 600 * plays
    StationSongDay.objects.create(
        station=station, song=song, day=day, plays=plays,
        listener_seconds=(average or 0) * seconds, reported_seconds=seconds if average is not None else 0)
    return song


def review(station, song, stars, message='', *, verified=True, ip='10.0.0.1'):
    return Reviews.objects.create(station=station, song=song, stars=stars, message=message, verified=verified,
                                  ip_address=ip, user_identifier=f'dispozitiv-{ip}')


def week(compare=PREVIOUS_PERIOD, interval=DAY, last=TODAY):
    return window_between(last - timedelta(days=6), last, interval, compare, now=NOW)


@override_settings(CACHES=LOCMEM_CACHE)  # the fragments' cache is this process's own (parallel tests share Redis)
class StatsTestCase(PartnerAdminTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        for agreement in (self.agreement, self.other):  # Home is the statistics, not the stations' checklist
            self.check_stations(PartnerAccount.objects.get(agreement=agreement))
        self.main, self.kids = self.station('radio-unu'), self.station('radio-unu-copii')
        self.stranger = self.station('radio-doi')

    def request(self, user=None, **params):
        request = RequestFactory().get('/portal/', params)
        request.user = user or self.partner
        return request


class NumbersTests(StatsTestCase):
    def test_a_week_against_the_one_before_today_a_gap(self):
        for offset, (main, kids) in enumerate(((30, 5), (10, 5))):  # yesterday, the day before
            listening_day(self.main, TODAY - timedelta(days=1 + offset), average=main, plays=200)
            listening_day(self.kids, TODAY - timedelta(days=1 + offset), average=kids, reported_hours=12, plays=50)
        listening_day(self.main, TODAY - timedelta(days=8), average=20, plays=300)  # the week before, the same weekday
        listening_day(self.main, TODAY - timedelta(days=7), average=4, plays=10)  # the week before, today's weekday
        listening_day(self.stranger, TODAY - timedelta(days=13), average=0)  # the roll-ups hold the week before

        average = stats.metric([self.main, self.kids], week(), stats.AVERAGE)
        # Each station's time-weighted average, added: (30 + 10) / 2 for one, 5 for the other.
        self.assertEqual(average.value, 25)
        self.assertEqual([y for _x, y in average.points][-3:], [15, 35, None])  # today: a gap, not a zero
        # The week before counts only the days whose counterpart has numbers: not today's weekday.
        self.assertEqual(average.previous, 20)
        hours = stats.metric([self.main, self.kids], week(), stats.HOURS)
        self.assertEqual(hours.value, 30 * 24 + 10 * 24 + 2 * 5 * 12)
        self.assertEqual(stats.metric([self.main, self.kids], week(), stats.PLAYS).value, 500)
        self.assertEqual(stats.metric([self.main, self.kids], week(), stats.PEAK).value, 60)
        self.assertIsNone(stats.metric([self.main], week(NO_COMPARISON), stats.AVERAGE).previous)

    def test_nothing_filled_yet_is_none_not_zero(self):
        metric = stats.metric([self.main], week(), stats.AVERAGE)
        self.assertEqual((metric.value, metric.previous, metric.compare_points), (None, None, []))
        self.assertTrue(all(y is None for _x, y in metric.points))
        self.assertTrue(all(hour is None for hour in stats.by_hour([self.main], week())))

    def test_a_quiet_station_on_filled_days_is_zeros(self):
        rollups_from(self.stranger)
        metric = stats.metric([self.main], week(), stats.PLAYS)
        self.assertEqual((metric.value, metric.previous), (0, 0))
        self.assertEqual([y for _x, y in metric.points], [0] * 6 + [None])  # today: still a gap
        self.assertEqual({y for _x, y in metric.compare_points}, {0})
        for kind in (stats.AVERAGE, stats.HOURS, stats.PEAK):
            with self.subTest(kind=kind):
                metric = stats.metric([self.main], week(), kind)
                self.assertEqual((metric.value, metric.previous), (0, 0))
                self.assertTrue(all(y is None for _x, y in metric.points))  # no count sent: gaps, not zeros
        listening_day(self.main, TODAY - timedelta(days=2), average=0, hour=9)  # its server counted nobody, at 9
        cache.clear()  # the days kept (a fill moves their version)
        for kind in (stats.AVERAGE, stats.HOURS, stats.PEAK):
            with self.subTest(kind=kind, counted=True):
                metric = stats.metric([self.main], week(), kind)
                self.assertEqual([y for _x, y in metric.points], [None] * 4 + [0, None, None])
        hours = stats.by_hour([self.main], week())
        self.assertEqual((hours[9], hours[10]), (0, None))  # an hour without a count: a gap
        today = window_between(TODAY, TODAY, HOUR, NO_COMPARISON, now=NOW)
        self.assertIsNone(stats.metric([self.main], today, stats.AVERAGE).value)  # not counted until tomorrow

    def test_days_before_the_rollups_are_gaps_and_not_compared(self):
        rollups_from(self.stranger, days_ago=3)
        for kind in (stats.PLAYS, stats.AVERAGE):
            with self.subTest(kind=kind):
                metric = stats.metric([self.main], week(), kind)
                self.assertEqual((metric.value, metric.previous, metric.compare_points), (0, None, []))
        plays = stats.metric([self.main], week(), stats.PLAYS)
        self.assertEqual([y for _x, y in plays.points], [None] * 3 + [0] * 3 + [None])

    def test_hours_of_the_day_and_hourly_buckets(self):
        listening_day(self.main, TODAY - timedelta(days=1), average=30, hour=8)
        listening_day(self.kids, TODAY - timedelta(days=1), average=5, hour=20)

        hours = stats.by_hour([self.main, self.kids], week())
        self.assertEqual((hours[8], hours[20], hours[3]), (30, 5, None))  # no count at 3: a gap
        self.assertEqual(stats.busiest(hours), [8, 20])
        self.assertEqual(stats.busiest_span(hours), (7, 11))  # the four hours in a row with the most, 8 inside
        self.assertIsNone(stats.busiest_span([0] * HOURS))
        hourly = window_between(TODAY - timedelta(days=1), TODAY - timedelta(days=1), HOUR, NO_COMPARISON, now=NOW)
        points = dict(stats.metric([self.main, self.kids], hourly, stats.AVERAGE).points)
        eight = datetime.combine(TODAY - timedelta(days=1), time(8), listening_days.DAY_TIME_ZONE)
        self.assertEqual(points[timezone.localtime(eight)], 30)

    def test_hls_listeners_apart_and_together_and_a_gap_before_their_recording(self):
        rollups_from(self.stranger)
        listening_day(self.main, TODAY - timedelta(days=3), average=30)  # before the HLS recording began
        listening_day(self.main, TODAY - timedelta(days=2), average=30, hls=6, total_peak=70)
        listening_day(self.kids, TODAY - timedelta(days=2), reported_hours=0, hls=2)  # no count from its server
        average = stats.metric([self.main, self.kids], week(), stats.AVERAGE)
        self.assertEqual([y for _x, y in average.servers][-4:], [30, 30, None, None])
        self.assertEqual([y for _x, y in average.hls][-4:], [None, 8, None, None])  # before: a gap, never 0
        self.assertEqual([y for _x, y in average.points][-4:], [30, 38, None, None])
        self.assertEqual(average.value, 30 + 6 + 2)  # each station's servers' and HLS averages, added
        hours = stats.metric([self.main, self.kids], week(), stats.HOURS)
        self.assertEqual(hours.value, 30 * 24 * 2 + (6 + 2) * 24)
        self.assertEqual(stats.metric([self.main], week(), stats.PEAK).value, 70)  # both at once
        self.assertEqual(stats.metric([self.main], week(), stats.PEAK).hls[-3][1], 12)
        kids = stats.metric([self.kids], week(), stats.AVERAGE)  # its server sends nothing: the HLS alone
        self.assertEqual((kids.value, [y for _x, y in kids.servers][-3], [y for _x, y in kids.points][-3]), (2, None, 2))
        self.assertTrue(stats.counted([self.kids], week()))
        self.assertFalse(stats.reported([self.kids], week()))

    def test_hls_listeners_by_hour_and_by_station(self):
        listening_day(self.main, TODAY - timedelta(days=1), average=30, hour=8, hls=4, hls_hour=20)
        listening_day(self.kids, TODAY - timedelta(days=1), average=5, hour=20)
        hours = stats.split_by_hour([self.main, self.kids], week())
        self.assertEqual((hours.servers[8], hours.servers[20], hours.servers[3]), (30, 5, None))
        self.assertEqual((hours.hls[8], hours.hls[20], hours.hls[3]), (0, 96, 0))  # recorded every hour
        self.assertEqual((hours.total[8], hours.total[20], hours.total[3]), (30, 101, 0))
        rows = {row.title: row for row in stats.per_station([self.main, self.kids], week())}
        main, kids = rows['Radio Unu'], rows['Radio Unu Copii']
        self.assertEqual((main.average, main.servers, main.hls), (34, 30, 4))
        self.assertEqual((kids.average, kids.servers, kids.hls), (5, 5, None))  # no HLS recorded for it: unknown

    def test_listeners_now_add_the_stations_fresh_count_and_ours(self):
        now_playing = StationsNowPlaying.objects.create(station=self.main, timestamp=timezone.now(), listeners=12,
                                                        raw_data={})
        Stations.objects.filter(pk=self.main.pk).update(latest_station_now_playing=now_playing)

        found = stats.listening_now([self.main, self.kids])
        self.assertEqual((found[self.main.pk].total, found[self.kids.pk].total), (12, None))
        self.assertEqual(stats.total_now(found).total, 12)
        StationsNowPlaying.objects.filter(pk=now_playing.pk).update(updated_at=timezone.now() - timedelta(hours=2))
        self.assertIsNone(stats._listening_now((self.main.pk,))[self.main.pk].total)

    def test_the_days_are_kept_until_new_ones_are_filled(self):
        listening_day(self.main, TODAY - timedelta(days=1), average=10)
        self.assertEqual(stats.metric([self.main], week(), stats.AVERAGE).value, 10)
        StationListeningDay.objects.update(listener_seconds=20 * 24 * 3600)
        self.assertEqual(stats.metric([self.main], week(), stats.AVERAGE).value, 10)
        overview_cache.bump(overview_cache.LISTENING)
        self.assertEqual(stats.metric([self.main], week(), stats.AVERAGE).value, 20)

    def test_the_url_chooses_one_of_the_owners_stations(self):
        self.assertEqual(stats.shown_stations(self.request()), [self.main, self.kids])
        self.assertEqual(stats.shown_stations(self.request(station=self.kids.pk)), [self.kids])
        self.assertEqual(stats.shown_stations(self.request(station=stats.ALL)), [self.main, self.kids])
        for wrong in (self.stranger.pk, 'nu'):
            with self.assertRaises(Http404):
                stats.shown_stations(self.request(station=wrong))
        self.assertEqual(stats.shown_stations(self.request(user=self.staff)), [])

    def test_top_songs_leave_out_jingles(self):
        played(self.main, 'Cântec', day=TODAY - timedelta(days=1), plays=3)
        played(self.kids, 'Cântec', day=TODAY - timedelta(days=1), plays=2)
        played(self.main, 'Radio Unu', day=TODAY - timedelta(days=1), plays=40, artist=None)
        played(self.stranger, 'Străin', day=TODAY - timedelta(days=1), plays=99)

        top = stats.top_songs([self.main, self.kids], week())
        self.assertEqual([(song.name, song.plays) for song in top], [('Cântec', 5)])
        self.assertEqual(top.total, 1)


class HomeTests(StatsTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.partner)

    def home(self, user=None, **params):
        if user is not None:  # a new sign-in starts a new session
            self.client.force_login(user)
        return self.client.get(reverse('admin:index'), params)

    def widget(self, slug, user=None, **params):
        if user is not None:
            self.client.force_login(user)
        return self.client.get(reverse('admin:ui_dashboard_widget', args=(PAGE, slug)), params, HTTP_HX_REQUEST='true')

    def test_a_station_owner_gets_its_own_home(self):
        page = self.home()
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.context['dashboard'].page, PAGE)
        self.assertEqual([cell.widget.slug for cell in page.context['dashboard'].cells][:3],
                         ['listening_now', 'average_listeners', 'listening_hours'])
        self.assertEqual(str(page.context['dashboard'].title), 'All your stations (2)')
        # Nobody listening now: 0, drawn; no day counted yet: the card says so.
        self.assertContains(self.widget('listening_now'), '<span class="el-mcard-value el-num">0</span>', html=True)
        self.assertContains(self.widget('average_listeners'), 'No listener data yet for this period')
        self.assertNotContains(page, reverse('admin:ui_dashboard_widget', args=(OVERVIEW, 'stations_live')))

    def test_a_quiet_owners_listener_cards_draw_their_zeros(self):
        rollups_from(self.stranger)
        listening_day(self.main, TODAY - timedelta(days=2), average=0)  # its server counted nobody
        dates = {'start': (TODAY - timedelta(days=6)).isoformat(), 'end': TODAY.isoformat()}
        for slug in ('listening_now', 'average_listeners', 'listening_hours', 'peak_listeners', 'busiest_hours'):
            with self.subTest(widget=slug):
                card = self.widget(slug, **dates)
                self.assertNotContains(card, 'el-chart-ph')
                self.assertNotContains(card, 'No listener')
                if slug != 'busiest_hours':
                    self.assertContains(card, '<span class="el-mcard-value el-num">0</span>', html=True)
        self.assertContains(self.widget('top_songs', **dates), 'No song data yet for this period')  # a list: words

    def test_stations_that_send_no_listener_count_say_so_not_zero(self):
        rollups_from(self.stranger)
        listening_day(self.main, TODAY - timedelta(days=2), reported_hours=0)  # songs, never a listener count
        dates = {'start': (TODAY - timedelta(days=6)).isoformat(), 'end': TODAY.isoformat()}
        for slug in ('average_listeners', 'listening_hours', 'peak_listeners', 'busiest_hours'):
            with self.subTest(widget=slug):
                card = self.widget(slug, **dates)
                self.assertContains(card, "Your stations don&#x27;t report their listener counts")
                self.assertContains(card, 'el-chart-ph')
                self.assertNotContains(card, 'el-mcard-value')
        one = self.widget('average_listeners', station=self.main.pk, **dates)
        self.assertContains(one, "The station doesn&#x27;t report its listener count")
        self.assertContains(self.widget('listening_now'), '<span class="el-mcard-value el-num">0</span>', html=True)
        today = {'start': TODAY.isoformat(), 'end': TODAY.isoformat()}  # nothing counted yet: that, not "not reported"
        self.assertContains(self.widget('average_listeners', **today), EMPTY_TEXTS['average_listeners'])

    def test_staff_keep_their_overview_and_never_open_a_partners_widget(self):
        page = self.home(self.staff)
        self.assertEqual(page.context['dashboard'].page, OVERVIEW)
        self.assertEqual(self.widget('listening_now', self.staff).status_code, 403)
        self.client.force_login(self.partner)
        staff_widget = reverse('admin:ui_dashboard_widget', args=(OVERVIEW, 'stations_live'))
        self.assertEqual(self.client.get(staff_widget, HTTP_HX_REQUEST='true').status_code, 403)

    def test_add_and_edit_offer_a_partner_only_its_own_widgets(self):
        catalogue = self.client.get(reverse('admin:ui_dashboard_catalogue', args=(PAGE,)))
        offered = {item['widget'].slug for group in catalogue.context['groups'] for item in group['items']}
        self.assertEqual(offered, set(DEFAULTS))
        staff_catalogue = self.client.get(reverse('admin:ui_dashboard_catalogue', args=(OVERVIEW,)))
        self.assertEqual(staff_catalogue.context['groups'], [])

        layout = reverse('admin:ui_dashboard_layout', args=(PAGE,))
        refused = self.client.post(layout, {'mode': 'arrange', 'widgets': ['listening_now', 'stations_live']})
        self.assertEqual(refused.status_code, 400)  # a staff widget is no choice of a partner's
        self.assertEqual(self.client.post(layout, {'mode': 'arrange', 'widgets': ['busiest_hours', 'listening_now']},
                                          HTTP_HX_REQUEST='true').status_code, 204)
        self.assertEqual([cell.widget.slug for cell in self.home().context['dashboard'].cells],
                         ['busiest_hours', 'listening_now'])
        self.assertEqual(self.client.post(reverse('admin:ui_dashboard_layout', args=(OVERVIEW,)),
                                          {'mode': 'arrange', 'widgets': ['stations_live']}).status_code, 400)

    def test_the_station_chip_sits_in_the_toolbars_row(self):
        page = self.home().content.decode()
        row = page[page.index('class="el-filter-row"'):]
        row = row[:row.index('</form>')]
        for words in ('Station', 'All (2)', 'Radio Unu', 'Radio Unu Copii', f'station={self.kids.pk}'):
            self.assertIn(words, row)
        self.assertNotIn('name="station"', row)  # all: nothing kept

    def test_one_station_through_the_url_and_all_again_without_it(self):
        listening_day(self.main, TODAY - timedelta(days=1), average=30)
        listening_day(self.kids, TODAY - timedelta(days=1), average=5)
        dates = {'start': (TODAY - timedelta(days=6)).isoformat(), 'end': TODAY.isoformat()}

        self.assertEqual(self.widget('average_listeners', **dates).context['data'].numbers.value, 35)
        page = self.home(station=self.kids.pk, **dates)
        self.assertIn('Radio Unu Copii', str(page.context['dashboard'].title))
        # Every card loads with it, the toolbar keeps it (its form, the interval and Compare chips).
        self.assertTrue(all(f'station={self.kids.pk}' in cell.url for cell in page.context['dashboard'].cells))
        self.assertContains(page, f'<input type="hidden" name="station" value="{self.kids.pk}">', html=True)
        chips = page.context['dashboard'].chips
        self.assertTrue(all(f'station={self.kids.pk}' in option['query'] for option in chips[0]['options']))
        self.assertEqual(self.widget('average_listeners', station=self.kids.pk, **dates).context['data'].numbers.value, 5)
        self.assertEqual(self.widget('listening_now', station=self.kids.pk).status_code, 200)
        # The next visit without it shows them all: nothing is remembered.
        self.assertEqual(str(self.home().context['dashboard'].title), 'All your stations (2)')
        self.assertEqual(self.widget('average_listeners', **dates).context['data'].numbers.value, 35)

    def test_another_owners_station_is_not_found(self):
        self.assertEqual(self.home(station=self.stranger.pk).status_code, 404)
        for slug in ('average_listeners', 'listening_now', 'uptime', 'outages', 'top_songs'):
            self.assertEqual(self.widget(slug, station=self.stranger.pk).status_code, 404, slug)

    def test_every_widget_draws_and_the_queries_do_not_grow(self):
        listening_day(self.main, TODAY - timedelta(days=1))
        played(self.main, 'Cântec', day=TODAY - timedelta(days=1))
        slugs = [cell.widget.slug for cell in self.home().context['dashboard'].cells]
        self.assertIn('stations', slugs)
        start = (TODAY - timedelta(days=6)).isoformat()
        self.assertContains(self.widget('stations', start=start, end=TODAY.isoformat()), 'Peak 20')
        few = {}
        for slug in slugs:
            cache.clear()
            with CaptureQueriesContext(connection) as queries:
                self.assertEqual(self.widget(slug).status_code, 200, slug)
            few[slug] = len(queries)
        for offset in range(2, 31):
            listening_day(self.main, TODAY - timedelta(days=offset))
            listening_day(self.kids, TODAY - timedelta(days=offset))
            played(self.kids, f'Cântec {offset}', day=TODAY - timedelta(days=offset))
        start = (TODAY - timedelta(days=29)).isoformat()
        for slug in slugs:
            cache.clear()
            with CaptureQueriesContext(connection) as queries:
                self.widget(slug, start=start, end=TODAY.isoformat())
            self.assertLessEqual(len(queries), few[slug], slug)

    def test_an_owner_of_one_station_sees_it_and_no_stations_list(self):
        single = station_agreement('radio-singur', email='singur@exemplu.test')
        user = self.ready_account(single, checked=True).user
        page = self.home(user)
        self.assertIn('Radio Singur', str(page.context['dashboard'].title))
        chip = page.context['dashboard'].chips[-1]
        self.assertEqual((str(chip['value']), len(chip['options'])), ('Radio Singur', 2))  # "All (1)" is the same
        self.assertNotIn('stations', [cell.widget.slug for cell in page.context['dashboard'].cells])
        self.assertEqual(self.widget('stations', user).status_code, 403)

    def test_many_stations_get_a_list_with_a_search(self):
        many = station_agreement(*(f'radio-{index}' for index in range(9)), email='multe@exemplu.test')
        page = self.home(self.ready_account(many, checked=True).user)
        self.assertTrue(page.context['dashboard'].chips[-1]['search'])
        self.assertContains(page, 'hx-get="/portal/"')
        self.assertContains(page, '<option value="all" selected>All (9)</option>')

    def test_uptime_and_outages_of_its_own_stations_only(self):
        for station in (self.main, self.kids, self.stranger):
            row = StationsUptime.objects.create(station=station, timestamp=timezone.now(), is_up=True, raw_data={})
            Stations.objects.filter(pk=station.pk).update(latest_station_uptime=row,
                                                          created_at=timezone.now() - timedelta(days=60))
        now = timezone.now()
        StationOutage.objects.create(station=self.kids, started_at=now - timedelta(hours=3),
                                     ended_at=now - timedelta(hours=2))
        StationOutage.objects.create(station=self.stranger, started_at=now - timedelta(hours=5))
        week = {'start': (TODAY - timedelta(days=6)).isoformat(), 'end': TODAY.isoformat()}
        with patch.object(uptime, 'log_started', return_value=now - timedelta(days=30)):
            card = self.widget('uptime', **week)
            self.assertLess(card.context['data'].value, 100)
            self.assertEqual(card.context['data'].outages, 1)
            outages = self.widget('outages', **week)
            self.assertContains(outages, 'Radio Unu Copii')
            self.assertNotContains(outages, 'radio-doi')
            self.assertContains(self.widget('stations', **week), '% up')
            one = {**week, 'station': self.main.pk}  # one station: its own uptime
            self.assertEqual(self.widget('uptime', **one).context['data'].value, 100.0)
            quiet = self.widget('outages', **one)  # its stream stayed on air: good news, not an empty card
            self.assertContains(quiet, 'data-all-clear')
            self.assertContains(quiet, 'No outages in this period')
        self.assertEqual(self.widget('uptime', self.staff).status_code, 403)

    def test_a_producer_has_no_numbers(self):
        producer = self.ready_account(producer_agreement()).user
        page = self.home(producer)
        self.assertEqual(page.status_code, 200)
        self.assertNotIn('dashboard', page.context)
        self.assertEqual(self.widget('listening_now', producer).status_code, 403)


class SongsAdminTests(StatsTestCase):
    def list(self, user=None, **params):
        self.client.force_login(user or self.partner)
        return self.client.get(reverse('admin:partners_partnersong_changelist'), params)

    def rows(self, **params):
        return {row.name: row for row in self.list(**params).context['cl'].result_list}

    def setUp(self):
        super().setUp()
        self.yesterday = TODAY - timedelta(days=1)
        self.today = patch.object(listening_days, 'local_day', return_value=TODAY)
        self.today.start()
        self.addCleanup(self.today.stop)

    def test_the_owners_songs_with_plays_listeners_and_reviews(self):
        loved = played(self.main, 'Cântec iubit', day=self.yesterday, plays=3, average=40)
        StationSongDay.objects.create(station=self.kids, song=loved, day=self.yesterday, plays=1,
                                      listener_seconds=20 * 600, reported_seconds=600)
        quiet = played(self.main, 'Cântec liniștit', day=self.yesterday, plays=5)
        played(self.stranger, 'Doar la alții', day=self.yesterday, plays=50)
        review(self.main, loved, 5, 'Minunat!', ip='10.0.0.1')
        review(self.kids, loved, 3, ip='10.0.0.2')
        review(self.main, loved, 1, 'Ascuns', verified=False, ip='10.0.0.3')
        review(self.stranger, loved, 1, 'Pe altă stație', ip='10.0.0.4')

        rows = self.rows()
        self.assertEqual(list(rows), ['Cântec liniștit', 'Cântec iubit'])  # the most played first
        song = rows['Cântec iubit']
        self.assertEqual((song.plays, song.reviews_count, song.stars), (4, 2, 4.0))
        self.assertEqual(stats.average_listeners(song), 35)  # 3 plays at 40, 1 at 20, by time
        self.assertIsNone(stats.average_listeners(rows['Cântec liniștit']))
        self.assertEqual(list(self.rows(o='-5')), ['Cântec iubit', 'Cântec liniștit'])  # by stars
        self.assertEqual(list(self.rows(reviewed='yes')), ['Cântec iubit'])
        self.assertEqual(list(self.rows(q='liniș')), ['Cântec liniștit'])
        self.assertEqual(list(self.rows(station=self.kids.pk)), ['Cântec iubit'])
        self.assertEqual(self.rows(station=self.kids.pk)['Cântec iubit'].plays, 1)
        self.assertEqual(self.rows(station=self.stranger.pk), {})

        page = self.client.get(reverse('admin:partners_partnersong_change', args=(loved.pk,)))
        self.assertContains(page, 'Minunat!')
        self.assertContains(page, 'Plays by station')
        # Its reviews lead to the partner's own Reviews (where it replies), as does the list's count.
        reviews = f"{reverse('admin:partners_partnerreview_changelist')}?song={loved.pk}"
        self.assertContains(page, reviews)
        mine = Reviews.objects.get(message='Minunat!')
        self.assertContains(page, reverse('admin:partners_partnerreview_change', args=(mine.pk,)))
        self.assertContains(self.list(), reviews)
        for hidden in ('Ascuns', 'Pe altă stație', '10.0.0.1', 'dispozitiv-'):
            self.assertNotContains(page, hidden)
        self.assertEqual(self.status(reverse('admin:partners_partnersong_change', args=(quiet.pk,))), 200)

    def test_the_period_tabs(self):
        played(self.main, 'Ieri', day=self.yesterday)
        played(self.main, 'Acum trei săptămâni', day=self.yesterday - timedelta(days=20))
        played(self.main, 'Acum două luni', day=self.yesterday - timedelta(days=60))
        self.assertEqual(set(self.rows()), {'Ieri', 'Acum trei săptămâni'})
        self.assertEqual(set(self.rows(period='7')), {'Ieri'})

    def test_another_partners_song_is_not_found_and_staff_are_refused(self):
        theirs = played(self.stranger, 'Doar la alții', day=self.yesterday)
        mine = played(self.main, 'Al meu', day=self.yesterday)
        self.assertEqual(self.status(reverse('admin:partners_partnersong_change', args=(theirs.pk,))), 404)
        self.assertEqual(self.status(reverse('admin:partners_partnersong_change', args=(mine.pk,))), 200)
        self.assertEqual(self.status(reverse('admin:partners_partnersong_changelist'), self.staff), 403)
        self.assertEqual(self.status(reverse('admin:partners_partnersong_change', args=(mine.pk,)), self.staff), 403)
        self.assertEqual(self.status(reverse('admin:radio_crestin_songs_changelist')), 403)
        producer = self.ready_account(producer_agreement()).user
        self.client.force_login(producer)
        self.assertEqual(self.client.get(reverse('admin:partners_partnersong_changelist')).status_code, 403)

    def test_nothing_played_yet_says_when_songs_appear(self):
        self.assertContains(self.list(), 'Songs appear here the day after your stations play them')

    def test_queries_do_not_grow_with_songs_or_reviews(self):
        song = played(self.main, 'Primul', day=self.yesterday)
        review(self.main, song, 5)
        self.list()
        with CaptureQueriesContext(connection) as few:
            self.list()
        for index in range(30):
            song = played(self.main if index % 2 else self.kids, f'Cântec {index}', day=self.yesterday, average=index)
            review(self.main, song, 4, 'Da', ip=f'10.0.2.{index}')
            review(self.kids, song, 2, 'Nu', ip=f'10.0.3.{index}')
        self.list()  # the sidebar's count of reviews waiting for a reply follows the new reviews once
        with CaptureQueriesContext(connection) as many:
            page = self.list()
        self.assertEqual(len(page.context['cl'].result_list), 25)
        self.assertEqual(len(many), len(few))
