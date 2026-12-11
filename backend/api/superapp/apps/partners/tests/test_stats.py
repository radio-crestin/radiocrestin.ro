"""The portal's "Statistici" (views/stats.py, services/stats.py): a station owner's listeners and songs from its own
stations' listening days, its songs' reviews (verified only, nothing about the reviewer), the empty states that say
why, the 404s for another owner's station and for a producer, the cache, and queries that don't grow with rows."""
from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from superapp.apps.radio_crestin.models import (
    Artists, Reviews, Songs, StationListeningDay, Stations, StationsNowPlaying, StationSongDay,
)
from superapp.apps.radio_crestin.services import listening_days

from ..services import stats
from .helpers import PortalTestCase, producer_agreement, station_agreement

EMAILS = 'superapp.apps.partners.services.answers.send_agreement_answer_emails.delay'
HOURS = listening_days.HOURS


def yesterday():
    return listening_days.local_day(timezone.now()) - timedelta(days=1)


def listening_day(station, days_ago=1, *, average=10, reported_hours=24, peak=None, plays=100, hour=9):
    """A filled day: `average` listeners for `reported_hours`, all counted at `hour` of the day."""
    reported = reported_hours * 3600
    by_hour = [0] * HOURS
    by_hour[hour] = reported
    return StationListeningDay.objects.create(
        station=station, day=yesterday() - timedelta(days=days_ago - 1), listener_seconds=average * reported,
        reported_seconds=reported, peak_listeners=peak if peak is not None else (average * 2 if reported else None),
        plays=plays, songs=plays // 2,
        listener_seconds_by_hour=[value * average for value in by_hour], reported_seconds_by_hour=by_hour,
    )


def played(station, name, *, plays=1, average=None, days_ago=1, artist='Corul Exemplu'):
    song = Songs.objects.create(name=name, artist=Artists.objects.get_or_create(name=artist)[0],
                                thumbnail_url=f'https://exemplu.test/{name}.jpg')
    seconds = 600 * plays
    StationSongDay.objects.create(
        station=station, song=song, day=yesterday() - timedelta(days=days_ago - 1), plays=plays,
        listener_seconds=(average or 0) * seconds, reported_seconds=seconds if average is not None else 0)
    return song


def review(station, song, stars, message='', *, verified=True, ip='10.0.0.1'):
    return Reviews.objects.create(station=station, song=song, stars=stars, message=message, verified=verified,
                                  ip_address=ip, user_identifier=f'dispozitiv-{ip}')


class StatsTestCase(PortalTestCase):
    def setUp(self):
        super().setUp()
        self.agreement = station_agreement('radio-exemplu', 'radio-exemplu-kids')
        with patch(EMAILS):
            self.onboard(self.agreement)
        self.main, self.kids = self.agreement.owner.stations.order_by('slug')
        self.client.get(reverse('partners:home'))  # the first page after the steps marks the account onboarded
        cache.clear()

    def get(self, name='partners:stats', **params):
        return self.client.get(reverse(name), params)


class ListenersPageTests(StatsTestCase):
    def test_the_owners_numbers_over_the_period(self):
        listening_day(self.main, 1, average=30, peak=70, plays=200, hour=8)
        listening_day(self.main, 2, average=10, peak=90, plays=100, hour=8)
        listening_day(self.kids, 1, average=5, reported_hours=12, plays=50, hour=20)
        listening_day(self.main, 8, average=1000)  # before the 7 days

        page = self.get()

        self.assertContains(page, 'Statistici')
        audience = page.context['audience']
        # Each station's time-weighted average, added: (30 + 10) / 2 for the first, 5 for the second.
        self.assertEqual(audience.average, 25)
        self.assertEqual(round(audience.hours), 30 * 24 + 10 * 24 + 5 * 12)
        self.assertEqual(audience.plays, 350)
        self.assertEqual([day.average for day in audience.days][-2:], [10, 35])
        self.assertEqual(audience.busiest_hours, [8, 20])
        self.assertContains(page, 'Pe stații')
        self.assertContains(page, 'Radio Exemplu Kids')
        self.assertEqual(page.context['day_chart'].series[0].ys[-1], 35)

    def test_one_station_has_its_peak(self):
        listening_day(self.main, 1, average=30, peak=70)
        listening_day(self.main, 3, average=10, peak=90)
        listening_day(self.kids, 1, average=500, peak=900)

        page = self.get(station=self.main.pk, days=30)

        self.assertEqual(page.context['audience'].average, 20)
        self.assertEqual(page.context['peak'].peak, 90)
        self.assertContains(page, 'vârf de 90 pe')
        self.assertEqual(len(page.context['audience'].days), 30)
        self.assertNotContains(page, 'Pe stații')
        self.assertEqual([series.name for series in page.context['day_chart'].series], ['Ascultători în medie', 'Vârf'])

    def test_listeners_now_add_the_stations_count_and_ours(self):
        now_playing = StationsNowPlaying.objects.create(station=self.main, timestamp=timezone.now(), listeners=12,
                                                        raw_data={})
        Stations.objects.filter(pk=self.main.pk).update(latest_station_now_playing=now_playing)
        listening_day(self.main)

        self.assertEqual(self.get().context['now'], 12)
        stale = timezone.now() - timedelta(hours=2)
        StationsNowPlaying.objects.filter(pk=now_playing.pk).update(updated_at=stale)
        self.assertIsNone(stats._listening_now([self.main])[self.main.pk])

    def test_no_days_yet_says_why(self):
        page = self.get()
        self.assertContains(page, 'Încă nu avem date pentru această perioadă')
        self.assertIsNone(page.context['day_chart'])

    def test_a_station_without_counts_says_so(self):
        listening_day(self.main, reported_hours=0)
        page = self.get(station=self.main.pk)
        self.assertContains(page, 'Stația nu ne trimite numărul de ascultători')
        self.assertIsNone(page.context['day_chart'])
        self.assertEqual(page.context['audience'].plays, 100)

    def test_the_first_day_we_have_is_named(self):
        listening_day(self.main, 2)
        self.assertContains(self.get(), 'Avem numere începând cu')

    def test_an_unknown_period_is_seven_days(self):
        listening_day(self.main)
        self.assertEqual(len(self.get(days=13).context['audience'].days), 7)

    def test_the_numbers_are_kept_until_new_days_come(self):
        listening_day(self.main, average=10)
        self.assertEqual(self.get().context['audience'].average, 10)
        StationListeningDay.objects.update(listener_seconds=20 * 24 * 3600)
        self.assertEqual(self.get().context['audience'].average, 10)
        listening_days.overview_cache.bump(listening_days.overview_cache.LISTENING)
        self.assertEqual(self.get().context['audience'].average, 20)

    def test_queries_do_not_grow_with_stations_or_days(self):
        listening_day(self.main)
        cache.clear()
        with CaptureQueriesContext(connection) as few:
            self.get(days=30, station=self.main.pk)
        for days_ago in range(2, 31):
            listening_day(self.main, days_ago)
            listening_day(self.kids, days_ago)
        cache.clear()
        with CaptureQueriesContext(connection) as many:
            page = self.get(days=30)
        self.assertEqual(len(page.context['rows']), 2)
        self.assertEqual(len(many), len(few))

    def test_the_home_page_sums_it_up(self):
        listening_day(self.main, average=40)
        page = self.get('partners:home')
        self.assertContains(page, 'Vedeți statisticile')
        self.assertEqual(page.context['listening']['audience'].average, 40)


class SongsPageTests(StatsTestCase):
    def test_the_songs_with_their_plays_audience_and_reviews(self):
        loved = played(self.main, 'Cântec iubit', plays=3, average=40)
        # The same song once on the other station.
        StationSongDay.objects.create(station=self.kids, song=loved, day=yesterday(), plays=1,
                                      listener_seconds=20 * 600, reported_seconds=600)
        quiet = played(self.main, 'Cântec liniștit', plays=5)
        review(self.main, loved, 5, 'Minunat!', ip='10.0.0.1')
        review(self.kids, loved, 3, '', ip='10.0.0.2')
        review(self.main, loved, 1, 'Ascuns', verified=False, ip='10.0.0.3')

        page = self.get('partners:songs')

        rows = {row.name: row for row in page.context['songs'].rows}
        self.assertEqual(list(rows), ['Cântec liniștit', 'Cântec iubit'])  # most played first
        self.assertEqual((rows['Cântec iubit'].plays, rows['Cântec iubit'].reviews, rows['Cântec iubit'].stars),
                         (4, 2, 4.0))
        # Listeners while it played, weighted by time: 3 plays at 40 and 1 at 20.
        self.assertEqual(rows['Cântec iubit'].average, 35)
        self.assertIsNone(rows['Cântec liniștit'].average)
        self.assertEqual(rows['Cântec liniștit'].reviews, 0)
        self.assertContains(page, 'Minunat!')
        self.assertNotContains(page, 'Ascuns')
        for private in ('10.0.0.1', 'dispozitiv-'):
            self.assertNotContains(page, private)
        self.assertEqual(self.get('partners:songs', sort='rating').context['songs'].rows[0].pk, loved.pk)
        self.assertEqual(self.get('partners:songs', sort='reviews').context['songs'].rows[0].pk, loved.pk)
        self.assertEqual(quiet.pk, self.get('partners:songs', sort='plays').context['songs'].rows[0].pk)

    def test_search_by_title_or_artist(self):
        played(self.main, 'Lumina lumii', artist='Grupul Har')
        played(self.main, 'Pace', artist='Corul Lumina')
        played(self.main, 'Bucurie')

        self.assertEqual({row.name for row in self.get('partners:songs', q='lumin').context['songs'].rows},
                         {'Lumina lumii', 'Pace'})
        page = self.get('partners:songs', q='nimic')
        self.assertContains(page, 'Nicio melodie găsită')
        self.assertContains(page, 'Ștergeți căutarea')

    def test_one_station_and_the_period(self):
        played(self.main, 'Pe principală')
        played(self.kids, 'Pe kids')
        played(self.main, 'Demult', days_ago=10)

        names = lambda **params: {row.name for row in self.get('partners:songs', **params).context['songs'].rows}  # noqa: E731
        self.assertEqual(names(station=self.kids.pk), {'Pe kids'})
        self.assertEqual(names(), {'Pe principală', 'Pe kids'})
        self.assertEqual(names(days=30), {'Pe principală', 'Pe kids', 'Demult'})

    def test_only_the_latest_reviews_show_and_a_song_continuing_from_before_is_not_listed(self):
        song = played(self.main, 'Multe recenzii')
        for index in range(5):
            review(self.main, song, 4, f'Recenzia {index}', ip=f'10.0.1.{index}')
        StationSongDay.objects.create(station=self.main, song=Songs.objects.create(name='Început alaltăieri'),
                                      day=yesterday(), plays=0, listener_seconds=600, reported_seconds=60)

        page = self.get('partners:songs')

        row = page.context['songs'].rows[0]
        self.assertEqual((row.reviews, len(row.latest)), (5, stats.LATEST_REVIEWS))
        self.assertContains(page, 'Ultimele 3 recenzii')
        self.assertEqual(page.context['songs'].count, 1)

    def test_pages(self):
        for index in range(stats.SONGS_PER_PAGE + 3):
            played(self.main, f'Cântec {index:02d}', plays=100 - index)
        first = self.get('partners:songs')
        self.assertEqual((first.context['songs'].count, first.context['songs'].pages), (28, 2))
        self.assertIn('page=2', first.context['next_url'])
        second = self.get('partners:songs', page=2)
        self.assertEqual(len(second.context['songs'].rows), 3)
        self.assertEqual(self.get('partners:songs', page='x').context['songs'].number, 1)

    def test_no_songs_yet_says_why(self):
        self.assertContains(self.get('partners:songs'), 'Încă nu avem date pentru această perioadă')

    def test_queries_do_not_grow_with_songs_or_reviews(self):
        song = played(self.main, 'Primul')
        review(self.main, song, 5)
        cache.clear()
        with CaptureQueriesContext(connection) as few:
            self.get('partners:songs')
        for index in range(20):
            song = played(self.main if index % 2 else self.kids, f'Cântec {index}', average=index)
            review(self.main, song, 4, 'Da', ip=f'10.0.2.{index}')
            review(self.kids, song, 2, 'Nu', ip=f'10.0.3.{index}')
        cache.clear()
        with CaptureQueriesContext(connection) as many:
            page = self.get('partners:songs', sort='rating')
        self.assertEqual(len(page.context['songs'].rows), 21)
        self.assertEqual(len(many), len(few))
        # Kept: the same page again reads no statistics.
        with CaptureQueriesContext(connection) as again:
            self.get('partners:songs', sort='rating')
        self.assertLess(len(again), len(many))


class ScopingTests(StatsTestCase):
    def test_another_owners_station_is_not_found(self):
        other = station_agreement('radio-altul', email='altul@exemplu.test')
        stranger = other.owner.stations.get()
        listening_day(stranger)
        for name in ('partners:stats', 'partners:songs'):
            self.assertEqual(self.get(name, station=stranger.pk).status_code, 404)
            self.assertEqual(self.get(name, station='abc').status_code, 404)

    def test_a_producer_has_no_statistics(self):
        self.client.logout()
        with patch(EMAILS):
            self.onboard(producer_agreement())
        for name in ('partners:stats', 'partners:songs'):
            self.assertEqual(self.get(name).status_code, 404)
        self.assertNotContains(self.get('partners:home'), reverse('partners:stats'))

    def test_signed_out_goes_to_sign_in(self):
        self.client.logout()
        response = self.get()
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('partners:login'), response['Location'])
