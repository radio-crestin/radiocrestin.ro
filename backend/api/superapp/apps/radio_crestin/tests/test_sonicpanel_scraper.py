"""SonicPanel's now-playing JSON, Radio Ekklesia's other source (its stream),
and how the two merge. The fixture is Radio Ekklesia's live answer of
2026-12-08 (radio.sonicpanel.ro/cp/get_info.php?p=8056)."""

import json
import re
from pathlib import Path
from types import SimpleNamespace

from django.test import SimpleTestCase

from superapp.apps.radio_crestin_scraping.scrapers.factory import ScraperFactory
from superapp.apps.radio_crestin_scraping.scrapers.html_scrapers import SonicPanelScraper
from superapp.apps.radio_crestin_scraping.scrapers.stream_id3 import StreamId3Scraper
from superapp.apps.radio_crestin_scraping.tasks.utils import merge_metadata_results
from superapp.apps.radio_crestin_scraping.utils.formatters import DataFormatter

FIXTURE = Path(__file__).parent / 'fixtures' / 'sonicpanel_get_info_radio_ekklesia.json'
SPLIT_ON_DASH = SimpleNamespace(split_character=' - ', station_name_regex=None,
                                artist_regex=None, title_regex=None)

# ffprobe's tags for https://radio.sonicpanel.ro/8056/stream: no StreamTitle.
EKKLESIA_STREAM_PROBE = {'format': {'tags': {
    'icy-br': '128', 'icy-genre': 'Crestin', 'icy-name': 'Radio Ekklesia', 'icy-pub': '1',
    'icy-sr': '44100', 'icy-url': 'radioekklesia.com',
}}}


def sonicpanel_song(answer):
    """(artist, name) the way a scrape stores them."""
    song = DataFormatter.format_station_data(
        SonicPanelScraper().extract_data(answer, SPLIT_ON_DASH)).current_song
    return song.artist, song.name


def scraped(name, artist, priority=1):
    return {'priority': priority, 'dirty_metadata': True, 'data': {
        'current_song': {'name': name, 'artist': artist, 'thumbnail_url': ''},
        'listeners': None, 'raw_data': [], 'error': []}}


class SonicPanelScraperTests(SimpleTestCase):
    def test_reads_the_live_answer_as_the_scrape_receives_it(self):
        data = SonicPanelScraper().extract_data(FIXTURE.read_text(), SPLIT_ON_DASH)
        data = DataFormatter.format_station_data(data)
        self.assertEqual((data.current_song.artist, data.current_song.name),
                         ('Alexandru Chirita', 'De ziua Ta Isus'))
        self.assertEqual(data.listeners, 82)

    def test_the_art_is_not_taken_as_the_song_cover(self):
        answer = json.loads(FIXTURE.read_text())
        self.assertIn('/musiclibrary/nowplay_', answer['art'])
        data = SonicPanelScraper().extract_data(answer, SPLIT_ON_DASH)
        self.assertIsNone(data.current_song.thumbnail_url)

    def test_a_double_space_around_the_dash_still_splits_artist_and_song(self):
        self.assertEqual(sonicpanel_song({'title': 'Gabi Gorcea si prietenii  - A venit in lume-aceasta'}),
                         ('Gabi Gorcea si prietenii', 'A venit in lume-aceasta'))
        self.assertEqual(sonicpanel_song({'title': 'Luiza Spiridon -  Emanuel'}),
                         ('Luiza Spiridon', 'Emanuel'))

    def test_every_title_in_the_live_history_has_a_song(self):
        for line in json.loads(FIXTURE.read_text())['history']:
            title = re.sub(r'^\d+\.\)\s*|<br>$', '', line)
            with self.subTest(title=title):
                artist, name = sonicpanel_song({'title': title})
                self.assertTrue(name)
                self.assertNotIn(' -', name)
                self.assertFalse(artist and artist.endswith(' '))

    def test_an_unexpected_answer_has_no_song(self):
        self.assertIsNone(SonicPanelScraper().extract_data('<html>').current_song)

    def test_is_registered(self):
        self.assertIsInstance(ScraperFactory.get_scraper('sonicpanel'), SonicPanelScraper)


class StreamId3StationNameTests(SimpleTestCase):
    def test_the_streams_name_is_not_a_song(self):
        scraper = StreamId3Scraper()
        tags = scraper._extract_metadata_from_probe(EKKLESIA_STREAM_PROBE)
        self.assertNotIn('title', tags)
        self.assertEqual(tags['icy-name'], 'Radio Ekklesia')
        self.assertIsNone(scraper.extract_data(tags, SPLIT_ON_DASH).current_song)

    def test_the_streams_title_is_the_song(self):
        probe = {'format': {'tags': {**EKKLESIA_STREAM_PROBE['format']['tags'],
                                     'StreamTitle': 'Luiza Spiridon - Emanuel'}}}
        data = StreamId3Scraper().extract_data(
            StreamId3Scraper()._extract_metadata_from_probe(probe), SPLIT_ON_DASH)
        self.assertEqual((data.current_song.artist, data.current_song.name), ('Luiza Spiridon', 'Emanuel'))


class MergeKeepsASongWholeTests(SimpleTestCase):
    def merged_song(self, results):
        song = merge_metadata_results(results)['results']['merged_data']['current_song']
        return song['artist'], song['name']

    def test_name_and_artist_come_from_one_source(self):
        # The stream's name, as the stream scraper used to report it, first.
        results = [scraped('Radio Ekklesia', ''), scraped('Emanuel', 'Luiza Spiridon')]
        self.assertEqual(self.merged_song(results), ('', 'Radio Ekklesia'))

    def test_equal_priorities_keep_their_order(self):
        results = [scraped('Emanuel', 'Luiza Spiridon'), scraped('Minunate sunt', 'Catalin si Ramona Lup')]
        self.assertEqual(self.merged_song(results), ('Luiza Spiridon', 'Emanuel'))

    def test_a_source_without_a_song_is_skipped(self):
        stream = {'priority': 2, 'dirty_metadata': True, 'data': {
            'current_song': None, 'listeners': None, 'raw_data': [], 'error': []}}
        self.assertEqual(self.merged_song([stream, scraped('Emanuel', 'Luiza Spiridon')]),
                         ('Luiza Spiridon', 'Emanuel'))
