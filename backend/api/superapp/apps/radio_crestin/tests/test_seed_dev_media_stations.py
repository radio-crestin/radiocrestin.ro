"""The dev media seed stores its Unsplash pictures where the CDN may fetch them."""
import shutil
import tempfile
from io import StringIO
from pathlib import Path
from unittest import mock

from django.core.files.storage import FileSystemStorage
from django.core.management import call_command
from django.test import TestCase

from ..management.commands import seed_dev_media_stations as seed
from ..models import (
    StationMetadataFetchCategories,
    StationPlaylistItems,
    Stations,
    StationsMetadataFetch,
    StationStreams,
)

DEVICE_ID = 'seed-test-device'


class SeedPicturesTests(TestCase):
    def setUp(self):
        self.media = Path(tempfile.mkdtemp())
        self.pictures = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.media)
        self.addCleanup(shutil.rmtree, self.pictures)
        storage = FileSystemStorage(location=self.media, base_url='https://storage.example.com/')
        for model in (Stations, StationPlaylistItems):
            field = model._meta.get_field('thumbnail')
            patcher = mock.patch.object(field, 'storage', storage)
            patcher.start()
            self.addCleanup(patcher.stop)

    def unsplash_ids(self):
        urls = [spec['thumbnail_url'] for spec in seed.SEED_STATIONS]
        urls += [item['thumbnail_url'] for spec in seed.SEED_STATIONS for item in spec['playlist_items']]
        return {match.group(1) for match in map(seed.UNSPLASH_PHOTO_ID.match, urls) if match}

    def run_seed(self):
        call_command('seed_dev_media_stations', device_ids=[DEVICE_ID],
                     pictures_dir=str(self.pictures), stdout=StringIO(), stderr=StringIO())

    def test_every_unsplash_picture_is_served_from_the_storage(self):
        for photo_id in self.unsplash_ids():
            (self.pictures / f'photo-{photo_id}.jpg').write_bytes(b'jpeg')
        self.run_seed()

        station = Stations.objects.get(slug='test-media-mix-dev')
        self.assertTrue(station.thumbnail_url.startswith('https://storage.example.com/stations/dev-seed-'))
        items = StationPlaylistItems.objects.filter(station__slug__endswith='-dev')
        unsplash_items = [item for item in items if item.thumbnail]
        self.assertTrue(unsplash_items)
        for item in unsplash_items:
            self.assertTrue(item.resolved_thumbnail_url.startswith('https://storage.example.com/playlist_items/'))
        youtube = items.filter(thumbnail_url__startswith='https://i.ytimg.com/').first()
        self.assertFalse(youtube.thumbnail)

    def test_a_rerun_reuses_the_stored_pictures(self):
        for photo_id in self.unsplash_ids():
            (self.pictures / f'photo-{photo_id}.jpg').write_bytes(b'jpeg')
        self.run_seed()
        stored = sorted(path.name for path in self.media.rglob('*.jpg'))
        self.run_seed()
        self.assertEqual(sorted(path.name for path in self.media.rglob('*.jpg')), stored)

    def test_a_missing_picture_keeps_the_unsplash_url(self):
        self.run_seed()
        station = Stations.objects.get(slug='test-media-mix-dev')
        self.assertFalse(station.thumbnail)
        self.assertTrue(station.thumbnail_url.startswith('https://images.unsplash.com/'))

    def test_only_the_bcev_clips_refresh_every_minute(self):
        self.run_seed()
        refresh = dict(Stations.objects.filter(slug__endswith='-dev')
                       .values_list('slug', 'playlist_refresh_seconds'))
        self.assertEqual(refresh.pop('test-bcev-live-dev'), 60)
        self.assertEqual(set(refresh.values()), {None})


class SeedFetchesNothingTests(TestCase):
    """The test stations make prod fetch nothing from another site."""

    def setUp(self):
        StationMetadataFetchCategories.objects.get_or_create(slug='stream_id3')
        pictures = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, pictures)
        call_command('seed_dev_media_stations', device_ids=[DEVICE_ID],
                     pictures_dir=pictures, stdout=StringIO(), stderr=StringIO())

    def test_no_test_station_keeps_a_stream_id3_fetcher(self):
        slugs = [spec['slug'] for spec in seed.SEED_STATIONS]
        fetchers = StationsMetadataFetch.objects.filter(
            station__slug__in=slugs, station_metadata_fetch_category__slug='stream_id3')
        self.assertFalse(fetchers.exists())

    def test_the_tv_channel_plays_from_our_cdn(self):
        station = Stations.objects.get(slug='test-tv-dev')
        urls = [station.stream_url,
                *StationStreams.objects.filter(station=station).values_list('stream_url', flat=True)]
        for url in urls:
            self.assertTrue(url.startswith('https://cdn.radiocrestin.ro/'), url)
