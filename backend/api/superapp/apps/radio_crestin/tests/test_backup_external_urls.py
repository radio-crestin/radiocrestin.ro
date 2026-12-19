from django.test import SimpleTestCase

from superapp.apps.backups.tasks.backup import extract_external_url_fields_from_fixture


class BackupExternalUrlsTests(SimpleTestCase):
    """A backup keeps the images its records link to, never a station's live stream."""

    def test_a_station_keeps_its_logo_but_not_its_stream(self):
        fixture = [{
            'model': 'radio_crestin.stations',
            'pk': 0,
            'fields': {
                'stream_url': 'https://stream.example.com/live.mp3',
                'thumbnail_url': 'https://cdn.example.com/stations/logo.png',
                'website': 'https://example.com/',
            },
        }]
        urls = [entry['url'] for entry in extract_external_url_fields_from_fixture(fixture)]
        self.assertEqual(urls, ['https://cdn.example.com/stations/logo.png'])
