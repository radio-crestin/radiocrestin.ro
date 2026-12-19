"""The TV apps' looping background videos (the fireplace): the public list, its cache, the admin and the seed."""
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ..models import BackgroundVideo
from .helpers import BUCKET_URL, OurBucket

LOCMEM_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
NO_TOOLBAR = {"SHOW_TOOLBAR_CALLBACK": lambda request: False}
FOLDER = 'background-videos/fireplace-embers/37941143ed/'
CDN = 'https://cdn.radiocrestin.ro/'


def seed(**options):
    call_command('seed_background_videos', stdout=open('/dev/null', 'w'), **options)


def get_videos(client):
    response = client.get('/api/v1/background-videos/')
    assert response.status_code == 200
    return response


@override_settings(CACHES=LOCMEM_CACHE, DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR)
class BackgroundVideosApiTests(TestCase):
    def setUp(self):
        # The site-wide page cache keys on the URL: one test's answer must not reach the next.
        cache.clear()

    def get(self):
        return get_videos(self.client)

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
            'hls_url': '',
            'qualities': [],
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


@override_settings(CACHES=LOCMEM_CACHE, DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR)
class BackgroundVideosOnOurCdnTests(OurBucket, TestCase):
    def setUp(self):
        super().setUp()
        cache.clear()

    def test_our_bucket_files_reach_the_apps_through_our_cdn(self):
        seed()

        video = get_videos(self.client).json()['videos'][0]

        self.assertEqual(video['slug'], 'fireplace-embers')
        self.assertEqual(video['video_url'], f'{CDN}{FOLDER}1080p-avc.mp4')
        self.assertEqual(video['hls_url'], f'{CDN}{FOLDER}master.m3u8')
        self.assertEqual(video['sound_url'], f'{CDN}{FOLDER}fire-crackle.m4a')
        self.assertEqual(video['poster_url'], f'{CDN}{FOLDER}poster.jpg?w=1920&f=webp')
        self.assertEqual([quality['name'] for quality in video['qualities']],
                         ['2160p-hevc', '1080p-hevc', '1080p-avc', '720p-avc'])
        self.assertEqual(video['qualities'][0], {
            'name': '2160p-hevc', 'url': f'{CDN}{FOLDER}2160p-hevc.mp4', 'width': 3840, 'height': 2160,
            'codecs': 'hvc1.2.4.L150.B0', 'bitrate': 10061095, 'bytes': 81042246,
        })


class SeedBackgroundVideosTests(TestCase):
    def test_seeds_the_one_fireplace_from_its_sources_with_its_credit(self):
        seed()

        video = BackgroundVideo.objects.get()
        self.assertEqual(video.slug, 'fireplace-embers')
        self.assertEqual(video.kind, 'fireplace')
        self.assertTrue(video.video_url.startswith('https://videos.pexels.com/'))
        self.assertTrue(video.sound_url.startswith('https://cdn.freesound.org/'))
        self.assertEqual((video.hls_url, video.qualities), ('', []))
        self.assertEqual(video.author, 'IslandHopper X')
        self.assertIn('Pexels License', video.license_note)
        self.assertIn('Creative Commons 0', video.license_note)
        self.assertTrue(video.poster_url and video.source_url and video.sound_source_url)

    def test_points_at_our_copies_under_the_bucket_root_given(self):
        seed()
        seed(media_base_url='https://bucket.example.com/public')

        video = BackgroundVideo.objects.get()
        base = f'https://bucket.example.com/public/{FOLDER}'
        self.assertEqual(video.video_url, base + '1080p-avc.mp4')
        self.assertEqual(video.hls_url, base + 'master.m3u8')
        self.assertEqual(video.poster_url, base + 'poster.jpg')
        self.assertEqual(video.sound_url, base + 'fire-crackle.m4a')
        self.assertEqual(video.qualities[-1]['url'], base + '720p-avc.mp4')
        self.assertNotIn('file', video.qualities[-1])

    def test_turns_off_the_retired_fireplaces_and_keeps_them(self):
        for slug in ('fireplace-hearth', 'fireplace-flames'):
            BackgroundVideo.objects.create(slug=slug, title=slug, video_url=f'https://cdn.example.com/{slug}.mp4')

        seed()

        self.assertEqual(
            dict(BackgroundVideo.objects.values_list('slug', 'enabled')),
            {'fireplace-hearth': False, 'fireplace-flames': False, 'fireplace-embers': True},
        )

    def test_keeps_a_disabled_video_disabled(self):
        seed()
        BackgroundVideo.objects.filter(slug='fireplace-embers').update(enabled=False)

        seed()

        self.assertFalse(BackgroundVideo.objects.get(slug='fireplace-embers').enabled)


class SeedOnS3Tests(OurBucket, TestCase):
    def test_finds_our_copies_in_the_public_bucket_by_itself(self):
        seed()

        self.assertEqual(BackgroundVideo.objects.get().hls_url, f'{BUCKET_URL}{FOLDER}master.m3u8')


@override_settings(CACHES=LOCMEM_CACHE, DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR)
class BackgroundVideoAdminTests(TestCase):
    def setUp(self):
        cache.clear()
        user = get_user_model().objects.create_superuser(email='admin@example.com', password='x')
        user.email_verified = timezone.now()
        user.save()
        self.client.force_login(user)

    def test_list_and_page_show_the_video(self):
        seed()
        video = BackgroundVideo.objects.get(slug='fireplace-embers')

        listing = self.client.get(reverse('admin:radio_crestin_backgroundvideo_changelist'))
        page = self.client.get(reverse('admin:radio_crestin_backgroundvideo_change', args=[video.id]))

        self.assertEqual(listing.status_code, 200)
        self.assertContains(listing, 'Jar și flăcări mici')
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, '<video src="https://videos.pexels.com/')
        self.assertContains(page, '<audio src="https://cdn.freesound.org/')
