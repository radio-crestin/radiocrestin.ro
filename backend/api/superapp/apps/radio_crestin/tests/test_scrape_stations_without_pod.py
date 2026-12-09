"""Celery scrapes every station that has no streaming pod. A station without
Live Transcoding whose timestamp source was 'id3_metadata' was skipped by
Celery and had no pod either: Radio Ekklesia, RVE Sibiu and Radio Flacăra
Rusaliilor kept one song from 2026-05-03 (found on 2026-12-08)."""

from pathlib import Path
from unittest.mock import patch

import httpx
from django.test import TestCase

from superapp.apps.radio_crestin_scraping.services.station_service import StationService
from superapp.apps.radio_crestin_scraping.tasks.scrape_all_stations import scrape_all_stations_metadata
from superapp.apps.radio_crestin_scraping.tasks.scrape_station_metadata import scrape_station_metadata

from ..models import MetadataTimestampSource, StationMetadataFetchCategories, StationsMetadataFetch
from .helpers import make_station
from .test_sonicpanel_scraper import EKKLESIA_STREAM_PROBE

FIXTURE = Path(__file__).parent / 'fixtures' / 'sonicpanel_get_info_radio_ekklesia.json'
QUEUE = 'superapp.apps.radio_crestin_scraping.tasks.scrape_all_stations.scrape_station_metadata.delay'
REAL_CLIENT = httpx.Client


def sonicpanel_client(**options):
    """An httpx client that gets the fixture from any URL, as SonicPanel sends it."""
    def answer(request):
        return httpx.Response(200, content=FIXTURE.read_bytes(),
                              headers={'content-type': 'application/json; charset=utf-8'})
    return REAL_CLIENT(transport=httpx.MockTransport(answer), **options)


def add_source(station, slug, url, priority=1):
    category, _ = StationMetadataFetchCategories.objects.get_or_create(slug=slug)
    return StationsMetadataFetch.objects.create(
        station=station, station_metadata_fetch_category=category, url=url, priority=priority)


def make_ekklesia():
    station = make_station('radio-ekklesia', transcode_enabled=False,
                           metadata_timestamp_source=MetadataTimestampSource.ID3_METADATA)
    # The stream first: on a tie it is now asked first.
    add_source(station, 'stream_id3', 'https://radio.sonicpanel.ro/8056/stream')
    add_source(station, 'sonicpanel', 'https://radio.sonicpanel.ro/cp/get_info.php?p=8056')
    return station


class StationsCeleryScrapesTests(TestCase):
    def test_every_enabled_station_without_transcoding_whatever_its_timestamp_source(self):
        id3 = make_station('rve-sibiu', transcode_enabled=False,
                           metadata_timestamp_source=MetadataTimestampSource.ID3_METADATA)
        polled = make_station('aripi-spre-cer', transcode_enabled=False,
                              metadata_timestamp_source=MetadataTimestampSource.SCRAPER)
        make_station('with-a-pod', transcode_enabled=True,
                     metadata_timestamp_source=MetadataTimestampSource.ID3_METADATA)
        make_station('turned-off', transcode_enabled=False, disabled=True)

        scraped = StationService.get_stations_with_metadata_fetchers().values_list('id', flat=True)
        self.assertEqual(set(scraped), {id3.id, polled.id})

    def test_a_private_station_has_no_pod_so_celery_scrapes_it(self):
        private = make_station('rve-radauti', transcode_enabled=True, is_public=False)
        make_station('rve-suceava', transcode_enabled=True)
        scraped = StationService.get_stations_with_metadata_fetchers().values_list('id', flat=True)
        self.assertEqual(set(scraped), {private.id})

    def test_the_periodic_task_queues_a_station_without_transcoding_on_id3_metadata(self):
        station = make_ekklesia()
        with patch(QUEUE) as queue:
            scrape_all_stations_metadata()
        queue.assert_called_once_with(station.id)


class EkklesiaScrapeTests(TestCase):
    def test_a_scrape_stores_the_song_sonicpanel_reports(self):
        station = make_ekklesia()
        with patch('superapp.apps.radio_crestin_scraping.tasks.utils.httpx.Client', sonicpanel_client), \
                patch('superapp.apps.radio_crestin_scraping.scrapers.stream_id3.ffmpeg.probe',
                      return_value=EKKLESIA_STREAM_PROBE):
            result = scrape_station_metadata(station.id)

        self.assertTrue(result['success'])
        station.refresh_from_db()
        now_playing = station.latest_station_now_playing
        self.assertEqual((now_playing.song.artist.name, now_playing.song.name),
                         ('Alexandru Chirita', 'De ziua Ta Isus'))
        self.assertEqual(now_playing.listeners, 82)
        self.assertEqual(now_playing.song.thumbnail_url, None)
