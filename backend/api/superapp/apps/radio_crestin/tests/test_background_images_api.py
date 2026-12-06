"""The TV apps' background pictures: the public list, its cache and the seed."""
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings

from ..models import BackgroundImage
from ..services.background_images import sized_url

LOCMEM_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}


@override_settings(CACHES=LOCMEM_CACHE,
                   DEBUG_TOOLBAR_CONFIG={"SHOW_TOOLBAR_CALLBACK": lambda request: False})
class BackgroundImagesApiTests(TestCase):
    def setUp(self):
        # The site-wide page cache keys on the URL: one test's answer must not reach the next.
        cache.clear()

    def get(self):
        response = self.client.get('/api/v1/background-images/')
        self.assertEqual(response.status_code, 200)
        return response

    def test_lists_only_the_enabled_pictures_with_their_credit(self):
        BackgroundImage.objects.create(
            image_url='https://images.unsplash.com/photo-1', description='Fog',
            photographer='Ana', source_url='https://unsplash.com/photos/a',
        )
        BackgroundImage.objects.create(image_url='https://images.unsplash.com/photo-2', enabled=False)

        images = self.get().json()['images']

        self.assertEqual(len(images), 1)
        self.assertEqual(images[0]['url'], 'https://images.unsplash.com/photo-1')
        self.assertEqual(images[0]['photographer'], 'Ana')
        self.assertEqual(images[0]['source_url'], 'https://unsplash.com/photos/a')
        self.assertEqual(images[0]['time_of_day'], 'any')

    def test_is_cached_for_a_day_by_everyone(self):
        response = self.get()
        self.assertIn('public', response['Cache-Control'])
        self.assertIn('max-age=86400', response['Cache-Control'])
        self.assertEqual(response['Access-Control-Allow-Origin'], '*')

    def test_seed_loads_seventy_pictures_and_keeps_a_disabled_one_disabled(self):
        call_command('seed_background_images', stdout=open('/dev/null', 'w'))
        self.assertEqual(BackgroundImage.objects.count(), 70)
        self.assertTrue(BackgroundImage.objects.filter(time_of_day='night').exists())
        self.assertTrue(BackgroundImage.objects.filter(time_of_day='day').exists())
        first = BackgroundImage.objects.order_by('id').first()
        first.enabled = False
        first.save()

        call_command('seed_background_images', stdout=open('/dev/null', 'w'))

        self.assertEqual(BackgroundImage.objects.count(), 70)
        first.refresh_from_db()
        self.assertFalse(first.enabled)

    def test_unsplash_pictures_are_sized_others_left_alone(self):
        self.assertEqual(
            sized_url('https://images.unsplash.com/photo-1?w=10', 240),
            'https://images.unsplash.com/photo-1?w=240&q=80&fm=jpg&fit=crop',
        )
        self.assertEqual(sized_url('https://cdn.example.com/a.jpg', 240), 'https://cdn.example.com/a.jpg')
