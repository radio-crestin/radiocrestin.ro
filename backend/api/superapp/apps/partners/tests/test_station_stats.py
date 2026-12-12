"""The numbers in the right column of a station owner's station page (views/station_stats.py, services/station_summary.py):
loaded after the page, its own station's only, the period switch, the five numbers and where each leads."""
from datetime import timedelta

from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from superapp.apps.admin_portal.components.charts import BarChart
from superapp.apps.radio_crestin.models import StationOutage

from ..dashboard_widgets import EMPTY_TEXTS
from .test_partner_stats import TODAY, StatsTestCase, listening_day, played, review, rollups_from


class StationStatsTests(StatsTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.partner)

    def page(self, station, **params):
        return self.client.get(reverse('admin:partners_partnerstation_change', args=(station.pk,)), params)

    def stats(self, station, **params):
        return self.client.get(reverse('admin:partners_partnerstation_stats', args=(station.pk,)), params,
                               HTTP_HX_REQUEST='true')

    def test_the_page_opens_with_its_numbers_loading_and_no_statistics_section(self):
        page = self.page(self.main)
        url = reverse('admin:partners_partnerstation_stats', args=(self.main.pk,))
        rail = page.content.decode()[page.content.decode().index('class="el-record-rail"'):]
        self.assertIn(f'hx-get="{url}?days=7"', rail)  # in the right column, loaded after the page, a skeleton meanwhile
        self.assertIn('aria-busy="true"', rail)
        self.assertNotIn('statistics', [section.key for section in page.context['ui_station_sections']])
        self.assertNotIn('Listeners now', [str(fact.label) for fact in page.context['ui_key_facts']])
        self.assertContains(self.page(self.main, days=30), f'hx-get="{url}?days=30"')

    def test_the_five_numbers_most_important_first(self):
        rollups_from(self.stranger)
        listening_day(self.main, TODAY - timedelta(days=1), average=30)
        listening_day(self.main, TODAY - timedelta(days=8), average=20)
        played(self.main, 'Cântec drag', day=TODAY - timedelta(days=1), plays=3)
        review(self.main, None, 5, 'Frumos')
        review(self.main, None, 4, ip='10.0.0.2')
        now = timezone.now()
        StationOutage.objects.create(station=self.main, started_at=now - timedelta(hours=3),
                                     ended_at=now - timedelta(hours=2))

        card = self.stats(self.main)
        self.assertEqual(card.status_code, 200)
        numbers = card.context['numbers']
        self.assertEqual([str(stat.label) for stat in numbers],
                         ['Listening now', 'Average listeners', 'Listening hours', 'Uptime', 'Rating'])
        self.assertEqual(numbers[0].value, '0')
        self.assertEqual(numbers[1].value, '30')  # its time-weighted average on the days it reported, against 20
        self.assertIn('previous period', str(numbers[1].context))
        self.assertIn('Last outage', str(numbers[3].context))
        self.assertIn('2 reviews', str(numbers[4].context))
        self.assertIn('1 unopened', str(numbers[4].context))  # only a review with a message waits to be opened
        reviews = reverse('admin:partners_partnerreview_changelist')
        self.assertEqual(numbers[4].href, f'{reviews}?station={self.main.pk}')
        self.assertIn(f'station={self.main.pk}', numbers[1].href)  # the home, this station, these dates
        self.assertContains(card, 'Cântec drag')
        self.assertContains(card, 'aria-current="true"')
        self.assertNotContains(card, 'el-chart-ph')

    def test_two_bar_charts_a_day_without_a_count_a_gap(self):
        rollups_from(self.stranger)
        listening_day(self.main, TODAY - timedelta(days=1), average=30)  # counted at 9
        listening_day(self.main, TODAY - timedelta(days=3), reported_hours=0)  # songs, no listener count
        card = self.stats(self.main)
        days, hours = card.context['days_chart'], card.context['hours_chart']
        self.assertIsInstance(days, BarChart)
        self.assertEqual([y for _x, y in days.series[0].points], [None] * 5 + [30, None])  # not a 0 bar
        self.assertEqual([str(series.name) for series in days.series],  # its server's and HLS, stacked; no previous
                         ["Your station's server", 'Radio Creștin (HLS)'])  # period: two bars a day don't fit
        self.assertEqual({y for _x, y in days.series[1].points}, {None})  # no HLS recorded on these days: gaps
        self.assertEqual(hours.series[0].points[9], ('09:00', 30))
        self.assertIsNone(hours.series[0].points[10][1])
        self.assertEqual(card.context['busiest'], 'Most listeners: 08:00–12:00')
        self.assertContains(card, 'Most listeners: 08:00–12:00')
        for label in ('00', '06', '12', '18', '23'):  # every label shown, in the narrow column too
            self.assertContains(card, f'>{label}</text>')
        self.assertNotContains(card, 'el-chart-xmid')
        self.assertEqual(len(self.stats(self.main, days=30).context['days_chart'].categories), 30)

    def test_all_statistics_open_the_home_for_this_station_and_period(self):
        for days in (7, 30):
            with self.subTest(days=days):
                card = self.stats(self.main, days=days)
                url = card.context['home_url']
                self.assertContains(card, f'<a class="el-btn w-full justify-center mt-5" href="{escape(url)}">All statistics</a>', count=1)
                self.assertNotContains(card, 'target="_blank"')
                self.assertContains(card, '<div class="el-module-head"><h2 id="ui-station-stats-title">Statistics</h2></div>')
                board = self.client.get(url).context['dashboard']  # one of the owner's two stations, these days
                self.assertIn('Radio Unu', str(board.title))
                self.assertNotIn('All your stations', str(board.title))
                self.assertTrue(all(f'station={self.main.pk}' in cell.url for cell in board.cells))
                self.assertEqual((board.filters.first, board.filters.last), (TODAY - timedelta(days=days - 1), TODAY))

    def test_the_period_switch(self):
        rollups_from(self.stranger)
        listening_day(self.main, TODAY - timedelta(days=20), average=40)
        self.assertEqual(self.stats(self.main).context['summary'].average.value, 0)  # nobody in the last 7 days
        month = self.stats(self.main, days=30)
        self.assertEqual(month.context['summary'].days, 30)
        self.assertGreater(month.context['summary'].average.value, 0)
        self.assertEqual(self.stats(self.main, days=99).context['summary'].days, 7)  # not a choice: the first
        page = reverse('admin:partners_partnerstation_change', args=(self.main.pk,))
        self.assertContains(month, f'hx-push-url="{page}?days=7"')

    def test_another_partners_station_and_staff_are_refused(self):
        self.assertEqual(self.stats(self.stranger).status_code, 404)
        self.client.force_login(self.staff)
        self.assertEqual(self.stats(self.main).status_code, 403)
        self.assertEqual(self.page(self.main).status_code, 403)

    def test_a_station_without_numbers_yet(self):
        card = self.stats(self.kids)
        self.assertEqual([stat.value for stat in card.context['numbers']][:3], ['0', '—', '—'])
        self.assertContains(card, 'No reviews yet')
        self.assertContains(card, EMPTY_TEXTS['top_songs'])

    def test_a_station_that_sends_no_listener_count_says_so(self):
        rollups_from(self.stranger)
        listening_day(self.main, TODAY - timedelta(days=2), reported_hours=0)
        card = self.stats(self.main)
        numbers = card.context['numbers']
        self.assertEqual([numbers[1].value, numbers[2].value], ['—', '—'])
        self.assertEqual(str(numbers[1].context), "The station doesn't report its listener count")
        self.assertEqual((card.context['days_chart'], card.context['hours_chart']), (None, None))
        self.assertContains(card, "The station doesn&#x27;t report its listener count", count=4)  # 2 numbers, 2 charts
        listening_day(self.main, TODAY - timedelta(days=3), average=0)  # counted, and nobody listened: 0
        cache.clear()
        self.assertEqual(self.stats(self.main).context['numbers'][1].value, '0')

    def test_queries_do_not_grow_with_days_songs_or_reviews(self):
        rollups_from(self.stranger)
        with CaptureQueriesContext(connection) as few:
            self.stats(self.main, days=30)
        for offset in range(2, 30):
            listening_day(self.main, TODAY - timedelta(days=offset))
            played(self.main, f'Cântec {offset}', day=TODAY - timedelta(days=offset))
            review(self.main, None, 5, f'Mesaj {offset}', ip=f'10.0.1.{offset}')
        cache.clear()  # the days and the reviews' count the first card kept
        with CaptureQueriesContext(connection) as many:
            self.stats(self.main, days=30)
        self.assertLessEqual(len(many), len(few))
