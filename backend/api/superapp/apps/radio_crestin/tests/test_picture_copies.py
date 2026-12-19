"""Our copies of the TV pictures (services/picture_copies.py): stored once in our bucket, handed out by our
CDN, copied when a picture is saved, and by `manage.py copy_pictures` for the ones without a copy."""
import hashlib
import io
from datetime import datetime, timezone
from unittest.mock import patch

from django.core.cache import cache
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from PIL import Image

from ..models import BackgroundImage, DailyVerse
from ..services import daily_verse
from ..services.picture_copies import download_url, shown_url, store_copy
from ..tasks.copy_picture import copy_background_image
from .helpers import BUCKET_URL, OurBucket

LOCMEM_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
NO_TOOLBAR = {"SHOW_TOOLBAR_CALLBACK": lambda request: False}
UNSPLASH = 'https://images.unsplash.com/photo-1'
COPY = f'{BUCKET_URL}background-images/abc.jpg'
SHOWN = 'https://cdn.radiocrestin.ro/background-images/abc.jpg?w=1920&f=webp&q=80'


def jpeg() -> bytes:
    out = io.BytesIO()
    Image.new('RGB', (64, 36), '#c84').save(out, 'JPEG')
    return out.getvalue()


class DownloadUrlTests(SimpleTestCase):
    def test_an_unsplash_picture_is_downloaded_4k_wide(self):
        self.assertEqual(download_url(f'{UNSPLASH}?w=10&fit=crop'), f'{UNSPLASH}?w=3840&q=85&fm=jpg')

    def test_any_other_picture_as_it_is(self):
        self.assertEqual(download_url('https://pictures.example.com/a.jpg'), 'https://pictures.example.com/a.jpg')


class StoreCopyTests(OurBucket, TestCase):
    def test_keeps_a_picture_once_under_its_sha256(self):
        content = jpeg()
        name = f'background-images/{hashlib.sha256(content).hexdigest()}.jpg'

        first, second = store_copy(content), store_copy(content)

        self.assertEqual(first, f'{BUCKET_URL}{name}')
        self.assertEqual(second, first)
        self.assertEqual(self.bucket.listdir('background-images')[1], [name.split('/')[1]])

    def test_refuses_what_is_not_a_picture(self):
        self.assertIsNone(store_copy(b'<html>not here</html>'))


class ShownUrlTests(OurBucket, TestCase):
    def test_our_copy_on_the_cdn_sized_for_a_1080p_screen(self):
        self.assertEqual(shown_url(UNSPLASH, COPY), SHOWN)

    def test_the_original_while_there_is_no_copy(self):
        self.assertEqual(shown_url(UNSPLASH, ''), UNSPLASH)


@override_settings(CACHES=LOCMEM_CACHE, DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR)
class PayloadsTests(OurBucket, TestCase):
    def setUp(self):
        super().setUp()
        cache.clear()

    def test_the_background_pictures_come_from_our_cdn_once_copied(self):
        BackgroundImage.objects.create(image_url=UNSPLASH, copy_url=COPY)
        BackgroundImage.objects.create(image_url='https://images.unsplash.com/photo-2')

        urls = sorted(picture['url'] for picture in self.client.get('/api/v1/background-images/').json()['images'])

        self.assertEqual(urls, sorted([SHOWN, 'https://images.unsplash.com/photo-2']))

    def test_the_daily_verse_picture_comes_from_our_cdn_once_copied(self):
        DailyVerse.objects.create(reference='Psalmii 23:1', text='Domnul este Păstorul meu',
                                  image_url=UNSPLASH, image_copy_url=COPY)

        body, _ = daily_verse.answer(datetime(2026, 12, 8, 12, tzinfo=timezone.utc))
        verse = body['verse']

        self.assertEqual(verse['image_url'], SHOWN)


class CopyOnSaveTests(OurBucket, TestCase):
    def test_a_new_picture_is_copied_once_saved(self):
        with patch('superapp.apps.radio_crestin.tasks.copy_picture.copy_background_image.delay') as delay:
            with self.captureOnCommitCallbacks(execute=True):
                image = BackgroundImage.objects.create(image_url=UNSPLASH)

        delay.assert_called_once_with(image.pk)

    def test_a_changed_picture_drops_the_old_copy(self):
        image = BackgroundImage.objects.create(image_url=UNSPLASH, copy_url=COPY)

        image.image_url = 'https://images.unsplash.com/photo-9'
        image.save()

        image.refresh_from_db()
        self.assertEqual(image.copy_url, '')

    def test_the_task_records_the_copy(self):
        image = BackgroundImage.objects.create(image_url=UNSPLASH)

        with patch('superapp.apps.radio_crestin.tasks.copy_picture.copy_picture', return_value=COPY):
            copy_background_image(image.pk)

        image.refresh_from_db()
        self.assertEqual(image.copy_url, COPY)

    def test_a_copy_of_a_picture_changed_meanwhile_is_not_recorded(self):
        image = BackgroundImage.objects.create(image_url=UNSPLASH)

        def change_then_copy(url):
            BackgroundImage.objects.filter(pk=image.pk).update(image_url='https://images.unsplash.com/photo-9')
            return COPY

        with patch('superapp.apps.radio_crestin.tasks.copy_picture.copy_picture', side_effect=change_then_copy):
            copy_background_image(image.pk)

        image.refresh_from_db()
        self.assertEqual(image.copy_url, '')


class CopyPicturesCommandTests(OurBucket, TestCase):
    def test_copies_every_picture_without_a_copy(self):
        missing = BackgroundImage.objects.create(image_url=UNSPLASH)
        failing = BackgroundImage.objects.create(image_url='https://images.unsplash.com/photo-broken')
        BackgroundImage.objects.create(image_url='https://images.unsplash.com/photo-done', copy_url=COPY)
        verse = DailyVerse.objects.create(reference='Ioan 3:16', text='Fiindcă atât de mult', image_url=UNSPLASH)
        DailyVerse.objects.create(reference='Ioan 1:1', text='La început', image_url='')
        copies = {UNSPLASH: COPY}

        with patch('superapp.apps.radio_crestin.tasks.copy_picture.copy_picture', side_effect=copies.get) as copy:
            call_command('copy_pictures', stdout=io.StringIO())

        self.assertEqual(copy.call_count, 3)
        missing.refresh_from_db(), failing.refresh_from_db(), verse.refresh_from_db()
        self.assertEqual((missing.copy_url, failing.copy_url, verse.image_copy_url), (COPY, '', COPY))
