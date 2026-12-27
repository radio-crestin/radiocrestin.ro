"""A station owner's "My stations" list (admin/partner_station_list.py): its columns and how they count, its tabs,
filters, search and sorting, that it lists only the owner's own stations, and its cost. Synthetic owners only."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from superapp.apps.radio_crestin.models import (
    Artists, ListeningSessions, Reviews, Songs, StationListeningDay, StationOutage, Stations, StationsNowPlaying, StationsUptime,
)
from superapp.apps.radio_crestin.services import listening_days, uptime

from ..models import StationReview
from ..services import station_reviews
from .helpers import PortalTestCase, make_station, station_agreement

LIST = reverse('admin:partners_partnerstation_changelist')


def reported(station, is_up=True, since=None, at=None):
    station.latest_station_uptime = StationsUptime.objects.create(
        station=station, timestamp=at or timezone.now(), is_up=is_up, status_since=since or timezone.now(),
        raw_data={'source': 'ffmpeg_pod'})
    station.save(update_fields=['latest_station_uptime'])


def playing(station, listeners, started=None, updated=None, song=None):
    now_playing = StationsNowPlaying.objects.create(station=station, timestamp=started or timezone.now(),
                                                    listeners=listeners, raw_data={}, song=song)
    if updated is not None:
        StationsNowPlaying.objects.filter(pk=now_playing.pk).update(updated_at=updated)
    station.latest_station_now_playing = now_playing
    station.save(update_fields=['latest_station_now_playing'])


def review(station, stars, message='', verified=True, opened=False, number=[0]):  # noqa: B006 (a counter)
    number[0] += 1
    return Reviews.objects.create(station=station, stars=stars, message=message, verified=verified,
                                  ip_address=f'192.0.2.{number[0] % 250 + 1}',
                                  owner_opened_at=timezone.now() if opened else None)


class StationListTestCase(PortalTestCase):
    def setUp(self):
        super().setUp()
        self.agreement = station_agreement('radio-unu', 'radio-doi', 'radio-trei')
        self.partner = self.ready_account(self.agreement, checked=True).user  # the list, not the checklist
        stations = {station.slug: station for station in self.agreement.owner.stations.all()}
        self.unu, self.doi, self.trei = stations['radio-unu'], stations['radio-doi'], stations['radio-trei']
        self.other = station_agreement('radio-altul', email='altul@exemplu.test').owner.stations.get()
        self.client.force_login(self.partner)

    def rows(self, query=''):
        response = self.client.get(LIST + query)
        self.assertEqual(response.status_code, 200)
        return response, list(response.context['cl'].result_list)

    def titles(self, query=''):
        return [station.slug for station in self.rows(query)[1]]

    def row(self, station):
        return next(found for found in self.rows()[1] if found.pk == station.pk)


class ColumnTests(StationListTestCase):
    def test_listeners_now_add_a_fresh_report_and_our_stream(self):
        playing(self.unu, 12)
        now = timezone.now()
        ListeningSessions.objects.create(station=self.unu, anonymous_session_id='a', start_time=now, last_activity=now)
        playing(self.doi, 30, updated=now - timedelta(hours=2))  # an old report doesn't count
        self.assertEqual(self.row(self.unu).listeners_now, 13)
        doi = self.row(self.doi)
        self.assertIsNone(doi.reported_now)
        self.assertContains(self.client.get(LIST), '>13<', html=False)

    def test_peak_and_average_come_from_the_last_seven_whole_days(self):
        today = listening_days.local_day(timezone.now())
        for back, peak, average in ((1, 40, 10), (7, 60, 20), (8, 999, 999), (0, 999, 999)):
            StationListeningDay.objects.create(station=self.unu, day=today - timedelta(days=back),
                                               listener_seconds=average * 3600, reported_seconds=3600,
                                               peak_listeners=peak)
        row = self.row(self.unu)
        self.assertEqual(row.peak_listeners, 60)
        self.assertEqual(round(row.average_listeners), 15)  # time-weighted: (10 + 20) h / 2 h

    def test_peak_and_average_add_radio_crestins_hls_listeners(self):
        today = listening_days.local_day(timezone.now())
        StationListeningDay.objects.create(station=self.unu, day=today - timedelta(days=1), listener_seconds=10 * 3600,
                                           reported_seconds=3600, peak_listeners=40, hls_listener_seconds=4 * 86400,
                                           hls_recorded_seconds=86400, hls_peak_listeners=9, total_peak_listeners=45)
        StationListeningDay.objects.create(station=self.doi, day=today - timedelta(days=1), hls_listener_seconds=86400,
                                           hls_recorded_seconds=86400, hls_peak_listeners=3, total_peak_listeners=3)
        unu, doi = self.row(self.unu), self.row(self.doi)
        self.assertEqual((unu.peak_listeners, round(unu.average_listeners)), (45, 14))  # 10 from its server, 4 HLS
        self.assertEqual((doi.peak_listeners, round(doi.average_listeners)), (3, 1))  # no server count: the HLS alone

    def test_uptime_is_the_outage_logs_as_the_dashboards(self):
        now = timezone.now()
        for station in (self.unu, self.doi):
            Stations.objects.filter(pk=station.pk).update(created_at=now - timedelta(days=30))
            reported(station)
        began = uptime.log_started()
        StationOutage.objects.create(station=self.unu, started_at=max(began, now - timedelta(hours=3)),
                                     ended_at=max(began, now - timedelta(hours=3)) + timedelta(minutes=30))
        rows = {row.pk: row.uptime_percent for row in self.rows()[1]}
        expected = {row.pk: row.percent for row in uptime.per_station(
            [self.unu.pk, self.doi.pk], now - timedelta(days=7), now)}
        self.assertAlmostEqual(rows[self.unu.pk], expected[self.unu.pk], delta=0.05)
        self.assertLess(rows[self.unu.pk], 100)
        self.assertEqual(rows[self.doi.pk], 100)
        self.assertIsNone(rows[self.trei.pk])  # never checked

    def test_the_rating_counts_verified_reviews_and_the_unopened_ones_link_there(self):
        review(self.unu, 5, 'Frumos')
        review(self.unu, 4, 'Citit', opened=True)
        review(self.unu, 3)  # stars only: nothing to open
        review(self.unu, 1, 'Neverificat', verified=False)
        row = self.row(self.unu)
        self.assertEqual((row.review_count, row.unopened_reviews), (3, 1))
        self.assertAlmostEqual(row.rating, 4.0)
        html = self.client.get(LIST).content.decode()
        reviews = reverse('admin:partners_partnerreview_changelist')
        self.assertIn(f'href="{reviews}?station={self.unu.pk}&amp;view=unopened"', html)
        self.assertIn('1 unopened review', html)

    def test_the_stream_says_live_down_for_how_long_or_not_checked(self):
        reported(self.unu)
        reported(self.doi, is_up=False, since=timezone.now() - timedelta(hours=2))
        html = self.client.get(LIST).content.decode()
        self.assertIn('>Live<', html)
        self.assertIn('Down for 2 h', html)
        self.assertIn('>Not checked<', html)

    def test_the_song_playing_is_muted_when_stale(self):
        song = Songs.objects.create(name='Cântec vechi', artist=Artists.objects.create(name='Grup'))
        playing(self.unu, 3, started=timezone.now() - timedelta(hours=5), song=song)
        playing(self.doi, 3, song=Songs.objects.create(name='Cântec nou', artist=song.artist))
        html = self.client.get(LIST).content.decode()
        self.assertIn('<span class="el-muted" title="Not updated lately">Cântec vechi — Grup</span>', html)
        self.assertIn('>Cântec nou — Grup<', html)

    def test_the_station_shows_its_site_without_www(self):
        Stations.objects.filter(pk=self.unu.pk).update(website='https://www.radio-unu.test/acasa')
        self.assertContains(self.client.get(LIST), 'radio-unu.test<')


class FilterTests(StationListTestCase):
    def test_the_tabs(self):
        reported(self.unu)
        reported(self.doi, is_up=False)
        review(self.trei, 5, 'Nedeschis')
        self.assertEqual(self.titles('?view=live'), ['radio-unu'])
        self.assertEqual(self.titles('?view=down'), ['radio-doi'])
        self.assertEqual(self.titles('?view=unopened'), ['radio-trei'])

    def test_to_check_lists_the_stations_waiting_for_the_owners_review(self):
        # Reviewed: its details saved or confirmed (services/station_reviews.py). One waits again (another owner's
        # station moved here): the bare address is the checklist (test_guided_path), a tab or a search the list.
        StationReview.objects.filter(station=self.trei).delete()
        station_reviews.forget(self.agreement.owner_id)
        self.assertEqual(self.titles('?view=to_check'), ['radio-trei'])
        rows = self.client.get(LIST + '?q=radio').content.decode().split('<tbody', 1)[1]
        self.assertEqual(rows.count('>To check</span>'), 1)  # the pill after its name

    def test_the_filters_search_and_sorting(self):
        playing(self.unu, 5)
        playing(self.doi, 50)
        review(self.unu, 5)
        review(self.doi, 2)
        self.assertEqual(self.titles('?listeners=some'), ['radio-doi', 'radio-unu'])
        self.assertEqual(self.titles('?listeners=none'), ['radio-trei'])
        self.assertEqual(self.titles('?rating=4'), ['radio-unu'])
        self.assertEqual(self.titles('?rating=low'), ['radio-doi'])
        self.assertEqual(self.titles('?rating=none'), ['radio-trei'])
        self.assertEqual(self.titles('?q=doi'), ['radio-doi'])
        columns = response_columns = list(self.rows()[0].context['cl'].list_display)
        self.assertEqual(response_columns[:3], ['station_cell', 'stream_cell', 'listeners_cell'])
        listeners, rating = columns.index('listeners_cell'), columns.index('rating_cell')
        self.assertEqual(self.titles(f'?o=-{listeners}'), ['radio-doi', 'radio-unu', 'radio-trei'])
        self.assertEqual(self.titles(f'?o=-{rating}'), ['radio-unu', 'radio-doi', 'radio-trei'])
        self.assertEqual(self.titles(), ['radio-doi', 'radio-trei', 'radio-unu'])  # by name


class ScopeTests(StationListTestCase):
    def test_only_the_owners_enabled_stations(self):
        make_station('radio-oprit', disabled=True, owner=self.agreement.owner)
        self.assertEqual(sorted(self.titles()), ['radio-doi', 'radio-trei', 'radio-unu'])

    def test_staff_get_no_partner_list(self):
        staff = get_user_model().objects.create_superuser(email='echipa@exemplu.test', password='x')
        get_user_model().objects.filter(pk=staff.pk).update(email_verified=timezone.now())
        self.client.force_login(staff)
        self.assertEqual(self.client.get(LIST).status_code, 403)

    def test_the_list_costs_the_same_however_many_stations(self):
        def count():
            self.client.get(LIST + '?q=')  # the list, the new stations waiting for their review
            with CaptureQueriesContext(connection) as queries:
                self.assertEqual(self.client.get(LIST + '?q=').status_code, 200)
            return len(queries)

        few = count()
        for index in range(6):
            station = make_station(f'radio-nou-{index}', owner=self.agreement.owner)
            reported(station)
            playing(station, index)
            review(station, 4, 'Bine')
        self.assertEqual(count(), few)
