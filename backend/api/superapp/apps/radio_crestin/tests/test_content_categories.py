"""Song and picture categories (moods): the starter set, the seed, the admin, and `categories` in the
background pictures and in every song the apps are sent."""
import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from ..models import Artists, BackgroundImage, ContentCategory, Songs, StationsNowPlaying, StationsNowPlayingHistory
from .helpers import DUMMY_CACHE, make_station

NO_TOOLBAR = {"SHOW_TOOLBAR_CALLBACK": lambda request: False}
LOCMEM_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
STARTER_SLUGS = {'praise', 'thanksgiving', 'prayer', 'calm', 'hope', 'heaven', 'nature', 'christmas', 'easter',
                 'children'}


def category(slug):
    return ContentCategory.objects.get(slug=slug)


class StarterCategoriesTests(TestCase):
    def test_the_migrations_made_the_starter_moods_with_english_names(self):
        self.assertTrue(STARTER_SLUGS <= set(ContentCategory.objects.values_list('slug', flat=True)))
        self.assertEqual(category('christmas').name, 'Christmas')

    def test_the_seed_tags_its_pictures_but_keeps_an_editors_choice(self):
        call_command('seed_background_images', stdout=open('/dev/null', 'w'))
        snowy = BackgroundImage.objects.get(description='Pine trunks in fresh snow')
        self.assertIn('christmas', snowy.categories.values_list('slug', flat=True))
        self.assertFalse(BackgroundImage.objects.filter(categories__isnull=True).exists())

        snowy.categories.set([category('children')])
        call_command('seed_background_images', stdout=open('/dev/null', 'w'))

        self.assertEqual(list(snowy.categories.values_list('slug', flat=True)), ['children'])


@override_settings(CACHES=LOCMEM_CACHE, DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR)
class BackgroundImageCategoriesApiTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_each_picture_lists_its_category_slugs(self):
        snow = BackgroundImage.objects.create(image_url='https://images.unsplash.com/photo-snow')
        snow.categories.set([category('christmas'), category('calm')])
        BackgroundImage.objects.create(image_url='https://images.unsplash.com/photo-plain')

        images = {image['url']: image for image in self.client.get('/api/v1/background-images/').json()['images']}

        self.assertEqual(images['https://images.unsplash.com/photo-snow']['categories'], ['calm', 'christmas'])
        self.assertEqual(images['https://images.unsplash.com/photo-plain']['categories'], [])

    def test_one_query_for_the_categories_of_every_picture(self):
        for n in range(5):
            BackgroundImage.objects.create(image_url=f'https://images.unsplash.com/photo-{n}').categories.add(
                category('nature'))
        with CaptureQueriesContext(connection) as ctx:
            self.client.get('/api/v1/background-images/')
        category_queries = [q for q in ctx.captured_queries if 'content_categories' in q['sql']]
        self.assertEqual(len(category_queries), 1)


@override_settings(CACHES=DUMMY_CACHE, DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR)
class SongCategoriesInPayloadsTests(TestCase):
    """Additive: the song objects the apps already read carry the song's category slugs."""

    @classmethod
    def setUpTestData(cls):
        now = timezone.now()
        artist = Artists.objects.create(name='Corul Elim')
        cls.carol = Songs.objects.create(name='O, ce veste minunată', artist=artist)
        cls.carol.categories.set([category('christmas'), category('praise')])
        cls.plain = Songs.objects.create(name='Fără categorie', artist=artist)
        for slug, song in (('colinde', cls.carol), ('simplu', cls.plain)):
            station = make_station(slug)
            station.latest_station_now_playing = StationsNowPlaying.objects.create(
                station=station, timestamp=now, song=song, raw_data={}, error=None)
            station.save()
            StationsNowPlayingHistory.objects.create(
                station=station, timestamp=now - timedelta(minutes=5), song=song)

    def now(self):
        return int(timezone.now().timestamp())

    def test_stations_metadata(self):
        response = self.client.get('/api/v1/stations-metadata', {'timestamp': self.now()})
        songs = {s['slug']: s['now_playing']['song'] for s in response.json()['data']['stations_metadata']}
        self.assertEqual(songs['colinde']['categories'], ['praise', 'christmas'])
        self.assertEqual(songs['simplu']['categories'], [])

    def test_stations_metadata_changes(self):
        response = self.client.get('/api/v1/stations-metadata', {
            'timestamp': self.now(), 'changes_from_timestamp': self.now() - 3600})
        songs = {s['slug']: s['now_playing']['song'] for s in response.json()['data']['stations_metadata']}
        self.assertEqual(songs['colinde']['categories'], ['praise', 'christmas'])

    def test_stations(self):
        response = self.client.get('/api/v1/stations', {'timestamp': self.now()})
        songs = {s['slug']: s['now_playing']['song'] for s in response.json()['data']['stations']}
        self.assertEqual(songs['colinde']['categories'], ['praise', 'christmas'])
        self.assertEqual(songs['simplu']['categories'], [])
        self.assertIn('has_lyrics', songs['colinde'])

    def test_stations_reads_the_categories_in_one_query(self):
        with CaptureQueriesContext(connection) as ctx:
            self.client.get('/api/v1/stations', {'timestamp': self.now()})
        category_queries = [q for q in ctx.captured_queries if 'content_categories' in q['sql']]
        self.assertEqual(len(category_queries), 1)

    def test_metadata_history(self):
        response = self.client.get('/api/v1/stations-metadata-history', {
            'station_slug': 'colinde', 'from_timestamp': self.now() - 3600, 'to_timestamp': self.now()})
        history = response.json()['data']['stations_metadata_history']['history']
        self.assertEqual(history[0]['song']['categories'], ['praise', 'christmas'])

    def test_graphql_song(self):
        query = '{ songs_by_pk(id: %d) { id categories } }' % self.carol.id
        response = self.client.post('/graphql', json.dumps({'query': query}), content_type='application/json')
        if response.status_code == 302:  # queries are redirected to GET for the CDN
            response = self.client.get(response['Location'])
        self.assertEqual(response.json()['data']['songs_by_pk']['categories'], ['praise', 'christmas'])


@override_settings(CACHES=LOCMEM_CACHE, DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR)
class CategoryAdminTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_superuser(email='admin@example.com', password='x'))

    def test_editors_tag_a_song(self):
        song = Songs.objects.create(name='Colind')

        response = self.client.post(reverse('admin:radio_crestin_songs_change', args=[song.id]), {
            'name': 'Colind', 'categories': [category('christmas').id], 'lyrics': '', 'synced_lyrics': '',
        })

        self.assertEqual(response.status_code, 302, getattr(response, 'context', None)
                         and response.context.get('errors'))
        self.assertEqual(list(song.categories.values_list('slug', flat=True)), ['christmas'])

    def test_editors_tag_a_picture(self):
        image = BackgroundImage.objects.create(image_url='https://images.unsplash.com/photo-x')

        response = self.client.post(reverse('admin:radio_crestin_backgroundimage_change', args=[image.id]), {
            'image_url': image.image_url, 'time_of_day': 'any', 'season': 'any',
            'categories': [category('prayer').id],
            'enabled': 'on', 'description': '', 'photographer': '', 'source_url': '',
        })

        self.assertEqual(response.status_code, 302, getattr(response, 'context', None)
                         and response.context.get('errors'))
        self.assertEqual(list(image.categories.values_list('slug', flat=True)), ['prayer'])

    def test_category_list_and_autocomplete_load(self):
        Songs.objects.create(name='Colind').categories.add(category('christmas'))
        changelist = self.client.get(reverse('admin:radio_crestin_contentcategory_changelist'))
        self.assertContains(changelist, 'Christmas')
        autocomplete = self.client.get(reverse('admin:autocomplete'), {
            'term': 'chri', 'app_label': 'radio_crestin', 'model_name': 'songs', 'field_name': 'categories'})
        self.assertEqual([r['text'] for r in autocomplete.json()['results']], ['Christmas'])
