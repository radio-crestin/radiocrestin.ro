"""A station's URL names its logo only once the file is in our bucket, and the
hourly task copies a missing logo back in (services/station_logos.py)."""
import io
from unittest.mock import patch

from django.core.files.base import ContentFile
from django.test import TestCase
from PIL import Image

from ..models import Stations
from ..services import station_logos
from ..tasks.copy_thumbnail import Download
from ..tasks.restore_station_logos import restore_station_logos
from .helpers import BUCKET_URL, OurBucket, make_station

OLDER_BUCKET_FILE = f'{station_logos.OLDER_BUCKETS[0]}stations/rve-sibiu.png'
OUR_FILE = f'{BUCKET_URL}stations/rve-sibiu.png'
S3_MISSING_FILE = b'<?xml version="1.0"?><Error><Code>AccessDenied</Code></Error>'


def logo() -> bytes:
    buffer = io.BytesIO()
    Image.new('RGB', (64, 64), 'navy').save(buffer, 'PNG')
    return buffer.getvalue()


class StationLogoTests(OurBucket, TestCase):
    def setUp(self):
        super().setUp()
        self.files = {}
        patcher = patch.object(station_logos, '_download', side_effect=lambda url: Download(content=self.files.get(url)))
        self.download = patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.object(station_logos.web_deploy, 'schedule')
        self.rebuild = patcher.start()
        self.addCleanup(patcher.stop)

    def _station(self, thumbnail_url):
        station = make_station('rve-sibiu', thumbnail='stations/rve-sibiu.png', thumbnail_url=thumbnail_url)
        station.refresh_from_db()
        self.rebuild.reset_mock()  # a new station rebuilds the website too
        return station

    def test_an_uploaded_logo_is_shown_once_saved(self):
        station = make_station('radio-unison')
        station.thumbnail.save('unison.png', ContentFile(logo()))
        station.refresh_from_db()
        self.assertEqual(station.thumbnail_url, f'{BUCKET_URL}stations/unison.png')

    def test_saving_a_station_whose_logo_is_not_in_our_bucket_keeps_the_url_it_shows(self):
        station = self._station(OLDER_BUCKET_FILE)
        station.title = 'RVE Sibiu 88.7'
        station.save()
        station.refresh_from_db()
        self.assertEqual(station.thumbnail_url, OLDER_BUCKET_FILE)

    def test_a_logo_only_in_the_older_bucket_is_copied_in_even_when_the_url_names_ours(self):
        self.files[OLDER_BUCKET_FILE] = logo()
        station = self._station(OUR_FILE)
        restored = restore_station_logos()
        self.assertEqual(restored, {'copied': ['rve-sibiu'], 'repointed': [], 'lost': []})
        with self.bucket.open('stations/rve-sibiu.png') as stored:
            self.assertEqual(stored.read(), logo())
        station.refresh_from_db()
        self.assertEqual(station.thumbnail_url, OUR_FILE)
        self.rebuild.assert_called_once()

    def test_the_url_a_station_shows_is_tried_first_and_then_names_our_copy(self):
        shown = 'https://radio.example/logo.png'
        self.files[shown] = logo()
        station = self._station(shown)
        restored = restore_station_logos()
        self.assertEqual(restored['copied'], ['rve-sibiu'])
        self.assertEqual(restored['repointed'], ['rve-sibiu'])
        self.assertEqual(self.download.call_args_list[0].args, (shown,))
        station.refresh_from_db()
        self.assertEqual(station.thumbnail_url, OUR_FILE)

    def test_what_is_no_picture_is_not_stored(self):
        self.files[OLDER_BUCKET_FILE] = S3_MISSING_FILE
        self._station(OUR_FILE)
        self.assertEqual(restore_station_logos()['lost'], ['rve-sibiu'])
        self.assertFalse(self.bucket.exists('stations/rve-sibiu.png'))

    def test_a_logo_found_nowhere_keeps_its_url_and_is_reported(self):
        station = self._station(OLDER_BUCKET_FILE)
        with self.assertLogs(station_logos.logger, 'ERROR') as logs:
            restored = restore_station_logos()
        self.assertEqual(restored['lost'], ['rve-sibiu'])
        self.assertIn('rve-sibiu', logs.output[0])
        station.refresh_from_db()
        self.assertEqual(station.thumbnail_url, OLDER_BUCKET_FILE)
        self.rebuild.assert_not_called()

    def test_logos_in_our_bucket_and_shown_are_left_alone(self):
        station = make_station('radio-unison')
        station.thumbnail.save('unison.png', ContentFile(logo()))
        make_station('no-logo')
        self.rebuild.reset_mock()
        self.assertEqual(restore_station_logos(), {'copied': [], 'repointed': [], 'lost': []})
        self.download.assert_not_called()
        self.rebuild.assert_not_called()
        self.assertEqual(Stations.objects.get(slug='radio-unison').thumbnail_url, f'{BUCKET_URL}stations/unison.png')
