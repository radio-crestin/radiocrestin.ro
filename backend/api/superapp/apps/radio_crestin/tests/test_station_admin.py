from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from ..models import StationsNowPlaying
from .helpers import make_station


class NowPlayingDisplayTests(TestCase):
    def test_timestamp_is_labelled_as_the_song_start(self):
        station = make_station('admin-station')
        station.latest_station_now_playing = StationsNowPlaying.objects.create(
            station=station, timestamp=timezone.now(), listeners=0,
            raw_data={})
        station.save(update_fields=['latest_station_now_playing'])
        self.client.force_login(get_user_model().objects.create_superuser(email='admin@example.com', password='x'))
        html = self.client.get(f'/portal/radio_crestin/stations/{station.pk}/change/').content.decode()
        card = html[html.index('id="ui-now-playing"'):html.index('id="ui-streaming"')]
        self.assertIn('Last report', card)  # no song: when it last reported
        self.assertNotIn('Updated:', card)


class StationListRowActionsTests(TestCase):
    """Production's first station has id 0: its row's actions still link to it."""

    def test_the_list_links_the_actions_of_the_station_with_id_0(self):
        make_station('station-zero', id=0)
        self.client.force_login(get_user_model().objects.create_superuser(email='admin@example.com', password='x'))
        response = self.client.get('/portal/radio_crestin/stations/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '/portal/radio_crestin/stations/0/row-menu/')
        menu = self.client.get('/portal/radio_crestin/stations/0/row-menu/')
        self.assertContains(menu, '/portal/radio_crestin/stations/0/scrape_single_station_sync/')
