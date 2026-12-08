"""The TV apps' looping background videos (the fireplace): the public list, its cache, the admin and the seed."""
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from ..models import BackgroundVideo

LOCMEM_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
OUR_COPIES = 'https://fsn1.your-objectstorage.com/prod-rke2-radiocrestin-admin-storage/public/background-videos/'


def seed(**options):
    call_command('seed_background_videos', stdout=open('/dev/null', 'w'), **options)


@override_settings(CACHES=LOCMEM_CACHE,
                   DEBUG_TOOLBAR_CONFIG={"SHOW_TOOLBAR_CALLBACK": lambda request: False})
class BackgroundVideosApiTests(TestCase):
    def setUp(self):
        # The site-wide page cache keys on the URL: one test's answer must not reach the next.
        cache.clear()

    def get(self):
        response = self.client.get('/api/v1/background-videos/')
        self.assertEqual(response.status_code, 200)
        return response

    def test_lists_only_the_enabled_videos_in_admin_order_with_their_sound(self):
        BackgroundVideo.objects.create(
            slug='second', title='Second', video_url='https://cdn.example.com/2.mp4', order=2,
        )
        BackgroundVideo.objects.create(
            slug='first', title='Șemineu', video_url='https://cdn.example.com/1.mp4', order=1,
            poster_url='https://cdn.example.com/1.jpg', sound_url='https://cdn.example.com/fire.m4a',
            author='Ana', source_url='https://www.pexels.com/video/1/',
        )
        BackgroundVideo.objects.create(
            slug='off', title='Off', video_url='https://cdn.example.com/off.mp4', enabled=False,
        )

        videos = self.get().json()['videos']

        self.assertEqual([video['slug'] for video in videos], ['first', 'second'])
        self.assertEqual(videos[0], {
            'id': videos[0]['id'],
            'slug': 'first',
            'title': 'Șemineu',
            'kind': 'fireplace',
            'video_url': 'https://cdn.example.com/1.mp4',
            'poster_url': 'https://cdn.example.com/1.jpg',
            'sound_url': 'https://cdn.example.com/fire.m4a',
            'author': 'Ana',
            'source_url': 'https://www.pexels.com/video/1/',
        })
        self.assertEqual(videos[1]['sound_url'], '')

    def test_romanian_letters_are_sent_as_they_are(self):
        BackgroundVideo.objects.create(slug='a', title='Șemineu', video_url='https://cdn.example.com/a.mp4')
        self.assertIn('Șemineu', self.get().content.decode())

    def test_is_cached_for_an_hour_by_everyone(self):
        BackgroundVideo.objects.create(slug='a', title='Șemineu', video_url='https://cdn.example.com/a.mp4')
        response = self.get()
        self.assertIn('public', response['Cache-Control'])
        self.assertIn('max-age=3600', response['Cache-Control'])
        self.assertIn('stale-if-error', response['Cache-Control'])
        self.assertEqual(response['Access-Control-Allow-Origin'], '*')

    def test_is_empty_before_any_video(self):
        self.assertEqual(self.get().json(), {'videos': []})

    def test_an_empty_list_is_cached_a_minute_only(self):
        # Asked for between a deploy's migration and its seed, an hour's empty copy hid the fireplace.
        cache_control = self.get()['Cache-Control']
        self.assertIn('max-age=60', cache_control)
        self.assertNotIn('stale-while-revalidate', cache_control)


class SeedBackgroundVideosTests(TestCase):
    def test_seeds_the_fireplaces_from_their_sources_with_their_credit(self):
        seed()

        videos = list(BackgroundVideo.objects.all())
        self.assertEqual(len(videos), 3)
        self.assertTrue(all(video.kind == 'fireplace' for video in videos))
        hearth = videos[0]
        self.assertEqual(hearth.slug, 'fireplace-hearth')
        self.assertTrue(hearth.video_url.startswith('https://videos.pexels.com/'))
        self.assertTrue(hearth.sound_url.startswith('https://cdn.freesound.org/'))
        self.assertEqual(hearth.author, 'dabatepatvideos')
        self.assertIn('Pexels License', hearth.license_note)
        self.assertIn('Creative Commons 0', hearth.license_note)
        self.assertTrue(all(video.poster_url and video.source_url and video.sound_source_url for video in videos))

    def test_points_at_our_copies_when_given_their_folder(self):
        seed()
        seed(media_base_url=OUR_COPIES.rstrip('/'))

        self.assertEqual(BackgroundVideo.objects.count(), 3)
        hearth = BackgroundVideo.objects.get(slug='fireplace-hearth')
        self.assertEqual(hearth.video_url, OUR_COPIES + 'fireplace-hearth.mp4')
        self.assertEqual(hearth.poster_url, OUR_COPIES + 'fireplace-hearth.jpg')
        self.assertEqual(hearth.sound_url, OUR_COPIES + 'fire-crackle.m4a')

    def test_keeps_a_disabled_video_disabled(self):
        seed()
        BackgroundVideo.objects.filter(slug='fireplace-flames').update(enabled=False)

        seed()

        self.assertFalse(BackgroundVideo.objects.get(slug='fireplace-flames').enabled)


@override_settings(CACHES=LOCMEM_CACHE,
                   DEBUG_TOOLBAR_CONFIG={"SHOW_TOOLBAR_CALLBACK": lambda request: False})
class BackgroundVideoAdminTests(TestCase):
    def setUp(self):
        cache.clear()
        user = get_user_model().objects.create_superuser(email='admin@example.com', password='x')
        self.client.force_login(user)

    def test_list_and_page_show_the_video(self):
        seed()
        video = BackgroundVideo.objects.get(slug='fireplace-hearth')

        listing = self.client.get(reverse('admin:radio_crestin_backgroundvideo_changelist'))
        page = self.client.get(reverse('admin:radio_crestin_backgroundvideo_change', args=[video.id]))

        self.assertEqual(listing.status_code, 200)
        self.assertContains(listing, 'Șemineu cu lemne')
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, '<video src="https://videos.pexels.com/')
        self.assertContains(page, '<audio src="https://cdn.freesound.org/')
