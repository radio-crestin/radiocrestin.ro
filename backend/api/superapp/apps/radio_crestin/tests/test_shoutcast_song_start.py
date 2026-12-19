"""A station without our HLS is scraped every 30 s, so its song was dated up to 30 s late: RVE
Sibiu's "O Little Town" (Matt Redman) showed its lyrics 23 s late on 2026-12-12. A Shoutcast
server says when it began each title (/played), on its own clock: Sibiu's ran 979 s slow, so the
title's age is measured against the Date header of the same answer. The answers below are RVE
Sibiu's of 2026-12-12 ~19:11 UTC."""

from datetime import datetime, timedelta, timezone as dt_timezone
from email.utils import format_datetime
from unittest.mock import patch

import httpx
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from superapp.apps.radio_crestin_scraping.scrapers.shoutcast import played_url, title_started_at
from superapp.apps.radio_crestin_scraping.tasks.scrape_station_metadata import scrape_station_metadata
from superapp.apps.radio_crestin_scraping.tasks.utils import merge_metadata_results

from ..models import MetadataTimestampSource
from .helpers import make_station
from .test_scrape_stations_without_pod import REAL_CLIENT, add_source

UTC = dt_timezone.utc
TITLE = 'Matt Redman - O Little Town'
STATS = {'currentlisteners': 35, 'servertitle': 'RVE Sibiu', 'songtitle': TITLE, 'streamstatus': 1}
PLAYED = [{'playedat': 1797101410, 'title': TITLE},
          {'playedat': 1797101039, 'title': 'Cartea martirilor - O carte pe saptamana'},
          {'playedat': 1797100849, 'title': 'Frandos Music - Bucurie de Crăciun'}]
SERVER_DATE = 'Sat, 12 Dec 2026 18:55:11 GMT'
OUR_NOW = datetime(2026, 12, 12, 19, 11, 30, tzinfo=UTC)


class PlayedUrlTests(SimpleTestCase):
    def test_the_list_beside_the_stats(self):
        self.assertEqual(played_url('https://stream.rvesibiu.ro/stats?json=1'),
                         'https://stream.rvesibiu.ro/played?type=json')

    def test_the_stream_id_stays(self):
        self.assertEqual(played_url('http://host:8000/stats?sid=2&json=1'), 'http://host:8000/played?sid=2&type=json')

    def test_an_address_that_is_not_the_stats_has_none(self):
        self.assertIsNone(played_url('https://api.aripisprecer.ro/v1/folk/current-song'))


class TitleStartedAtTests(SimpleTestCase):
    def test_sibius_answer_dates_the_song_on_our_clock(self):
        # The server's clock said 18:55:11 at our 19:11:30; its title began at its 18:50:10.
        self.assertEqual(title_started_at(PLAYED, TITLE, SERVER_DATE, OUR_NOW),
                         datetime(2026, 12, 12, 19, 6, 29, tzinfo=UTC))

    def test_another_newest_title_says_nothing(self):
        self.assertIsNone(title_started_at(PLAYED, 'Tabita Alexa - O noapte prea sfintita', SERVER_DATE, OUR_NOW))

    def test_without_the_servers_clock_nothing(self):
        self.assertIsNone(title_started_at(PLAYED, TITLE, None, OUR_NOW))
        self.assertIsNone(title_started_at(PLAYED, TITLE, 'not a date', OUR_NOW))

    def test_a_title_after_the_servers_now_is_not_trusted(self):
        self.assertIsNone(title_started_at(PLAYED, TITLE, 'Sat, 12 Dec 2026 18:50:05 GMT', OUR_NOW))

    def test_an_answer_that_is_no_list_says_nothing(self):
        self.assertIsNone(title_started_at({'error': 'x'}, TITLE, SERVER_DATE, OUR_NOW))
        self.assertIsNone(title_started_at([], TITLE, SERVER_DATE, OUR_NOW))


def scraped(name, artist, started_at=None, priority=1):
    return {'priority': priority, 'dirty_metadata': True, 'data': {
        'current_song': {'name': name, 'artist': artist, 'thumbnail_url': ''},
        'listeners': None, 'song_started_at': started_at, 'raw_data': [], 'error': []}}


class MergeTests(SimpleTestCase):
    def test_the_start_comes_from_a_source_naming_the_same_song(self):
        start = datetime(2026, 12, 12, 19, 6, 29, tzinfo=UTC)
        merged = merge_metadata_results([scraped('O Little Town', 'Matt Redman'),
                                         scraped('O Little Town', 'Matt Redman', start)])
        self.assertEqual(merged['results']['merged_data']['song_started_at'], start)

    def test_a_source_naming_another_song_does_not_date_it(self):
        merged = merge_metadata_results([scraped('O Little Town', 'Matt Redman'),
                                         scraped('Ninge cu stele', 'Catalin si Ramona Lup', OUR_NOW)])
        self.assertIsNone(merged['results']['merged_data']['song_started_at'])


def shoutcast_client(clock_behind, title_age, played_status=200):
    """An httpx client answering as Sibiu's server: its clock `clock_behind` ours, its title begun
    `title_age` ago."""
    def answer(request):
        server_now = datetime.now(UTC) - clock_behind
        if request.url.path == '/played':
            played = [{'playedat': (server_now - title_age).timestamp(), 'title': TITLE}, *PLAYED[1:]]
            return httpx.Response(played_status, json=played,
                                  headers={'date': format_datetime(server_now, usegmt=True)})
        return httpx.Response(200, json=STATS)

    return lambda **options: REAL_CLIENT(transport=httpx.MockTransport(answer), **options)


class SibiuScrapeTests(TestCase):
    def setUp(self):
        self.station = make_station('rve-sibiu', transcode_enabled=False,
                                    metadata_timestamp_source=MetadataTimestampSource.ID3_METADATA)
        add_source(self.station, 'shoutcast', 'https://stream.rvesibiu.ro/stats?json=1')

    def scrape(self, client):
        with patch('superapp.apps.radio_crestin_scraping.tasks.utils.httpx.Client', client):
            self.assertTrue(scrape_station_metadata(self.station.id)['success'])
        self.station.refresh_from_db()
        return self.station.latest_station_now_playing

    def test_a_new_song_is_dated_when_the_server_began_it(self):
        now_playing = self.scrape(shoutcast_client(timedelta(seconds=979), timedelta(seconds=23)))

        self.assertEqual((now_playing.song.artist.name, now_playing.song.name), ('Matt Redman', 'O Little Town'))
        self.assertAlmostEqual((timezone.now() - now_playing.timestamp).total_seconds(), 23, delta=2)
        history = self.station.now_playing_history.get()
        self.assertEqual(history.song_started_at, now_playing.timestamp)

    def test_without_the_list_a_new_song_is_dated_by_the_scrape(self):
        now_playing = self.scrape(shoutcast_client(timedelta(seconds=979), timedelta(seconds=23), played_status=404))

        self.assertEqual(now_playing.song.name, 'O Little Town')
        self.assertLess((timezone.now() - now_playing.timestamp).total_seconds(), 2)
