"""The TV apps' background pictures: the public list (the season's pictures whole, or 50 at a time), its caches,
the seed and the admin."""
import itertools
import json
from collections import Counter
from datetime import datetime, timezone as dt_timezone
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from ..management.commands.seed_background_images import DATA
from ..models import BackgroundImage
from ..services import background_images
from ..services.background_images import (
    PICTURES_FLOOR, batch_shares, filled, hour_seed, season_of, seconds_left_in_season, shows_at, sized_url,
)

LOCMEM_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
NO_TOOLBAR = {"SHOW_TOOLBAR_CALLBACK": lambda request: False}
API = '/api/v1/background-images/'
SEED_ENTRIES = json.loads(DATA.read_text())
PHOTO_NUMBERS = itertools.count(1)


def utc(*args):
    return datetime(*args, tzinfo=dt_timezone.utc)


def add_pictures(count, season='any', time_of_day='day', description=''):
    BackgroundImage.objects.bulk_create([
        BackgroundImage(image_url=f'https://images.unsplash.com/photo-{next(PHOTO_NUMBERS)}',
                        season=season, time_of_day=time_of_day, description=description)
        for _ in range(count)
    ])


def ids(answer):
    return {image['id'] for image in answer['images']}


def make(count, season, time_of_day, description='', categories=()):
    """Pictures as the pool holds them, without the database."""
    return [{'id': next(PHOTO_NUMBERS), 'season': season, 'time_of_day': time_of_day,
             'description': description, 'categories': list(categories)} for _ in range(count)]


def shown(pool, time_of_day):
    return sum(shows_at(picture, time_of_day) for picture in pool)


@override_settings(CACHES=LOCMEM_CACHE, DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR)
class BackgroundImagesApiTests(TestCase):
    """Without `season` or `batch`: the list the apps already in the stores read."""

    def setUp(self):
        # The site-wide page cache keys on the URL: one test's answer must not reach the next.
        cache.clear()

    def get(self, query=''):
        response = self.client.get(API + query)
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

    def test_the_apps_in_the_stores_get_todays_season_and_the_any_season_pictures_as_before(self):
        add_pictures(30, season='winter', description='Snowy forest')
        add_pictures(3, season='summer', time_of_day='night', description='Fireflies on the beach')
        add_pictures(2, season='autumn', description='Autumn leaves')
        add_pictures(2)
        # Apple TV and the cast receiver send the day (`?timestamp=`); the first Apple TV build sent nothing.
        for query in ('?timestamp=1765152000', ''):
            with self.subTest(query=query), patch.object(background_images.timezone, 'now',
                                                         return_value=utc(2026, 12, 8, 10)):
                body = self.get(query).json()

                self.assertEqual(list(body), ['images'])
                self.assertEqual(Counter(image['season'] for image in body['images']), {'winter': 30, 'any': 2})
                for image in body['images']:
                    self.assertIsInstance(image['id'], int)
                    for text in ('url', 'description', 'photographer', 'time_of_day'):
                        self.assertIsInstance(image[text], str)

    def test_the_list_follows_the_season_of_today(self):
        add_pictures(2, season='winter', description='Snowy forest')
        add_pictures(3, season='summer', description='Sunflower field')
        add_pictures(1)
        with patch.object(background_images.timezone, 'now', return_value=utc(2027, 7, 1, 12)):
            images = self.get().json()['images']

        self.assertEqual(Counter(image['season'] for image in images), {'summer': 3, 'any': 1})

    def test_is_kept_an_hour_on_the_server_one_list_for_each_season(self):
        add_pictures(2, season='autumn', description='Autumn leaves')
        add_pictures(3, season='winter', description='Snowy forest')
        autumn, winter = utc(2026, 11, 30, 21, 30), utc(2026, 11, 30, 22, 30)  # 23:30 and 00:30 in Bucharest

        def seasons(moment, query):
            with patch.object(background_images.timezone, 'now', return_value=moment):
                return Counter(image['season'] for image in self.get(query).json()['images'])

        self.assertEqual(seasons(autumn, '?timestamp=1'), {'autumn': 2})
        add_pictures(1, season='autumn', description='Autumn leaves')
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(seasons(autumn, '?timestamp=2'), {'autumn': 2})
        self.assertFalse([q for q in queries.captured_queries if 'background_images' in q['sql']])
        self.assertEqual(seasons(winter, '?timestamp=3'), {'winter': 3})

    def test_is_cached_for_a_day_by_everyone(self):
        with patch.object(background_images.timezone, 'now', return_value=utc(2026, 12, 8, 10)):
            response = self.get()
        self.assertIn('public', response['Cache-Control'])
        self.assertIn('max-age=86400', response['Cache-Control'])
        self.assertEqual(response['Access-Control-Allow-Origin'], '*')

    def test_no_cache_keeps_the_list_past_the_seasons_last_day(self):
        # 23:30 on 30 November in Bucharest: winter starts in half an hour, the day's address lasts till 02:00.
        with patch.object(background_images.timezone, 'now', return_value=utc(2026, 11, 30, 21, 30)):
            day_list = self.get('?timestamp=1764460800')
            batch = self.get('?season=current&batch=0&timestamp=1764536400')

        self.assertIn('max-age=1800,', day_list['Cache-Control'])
        self.assertIn('max-age=1800,', batch['Cache-Control'])

    def test_unsplash_pictures_are_sized_others_left_alone(self):
        self.assertEqual(
            sized_url('https://images.unsplash.com/photo-1?w=10', 240),
            'https://images.unsplash.com/photo-1?w=240&q=80&fm=jpg&fit=crop',
        )
        self.assertEqual(sized_url('https://cdn.example.com/a.jpg', 240), 'https://cdn.example.com/a.jpg')


class SeasonTests(SimpleTestCase):
    def test_the_season_follows_the_date_in_romania(self):
        cases = [
            (utc(2026, 11, 30, 21, 59), 'autumn'),  # 23:59 in Bucharest
            (utc(2026, 11, 30, 22, 0), 'winter'),  # midnight, 1 December
            (utc(2027, 1, 15, 12), 'winter'),
            (utc(2027, 2, 28, 21, 59), 'winter'),
            (utc(2027, 2, 28, 22, 0), 'spring'),
            (utc(2027, 5, 31, 20, 59), 'spring'),  # 23:59, summer time
            (utc(2027, 5, 31, 21, 0), 'summer'),
            (utc(2027, 8, 31, 21, 0), 'autumn'),
            (utc(2027, 10, 15, 12), 'autumn'),
        ]
        for moment, season in cases:
            with self.subTest(moment=moment):
                self.assertEqual(season_of(moment), season)

    def test_a_season_ends_at_midnight_in_romania_before_the_first_day_of_the_next(self):
        cases = [
            (utc(2026, 11, 30, 21, 30), 1800),  # 23:30 in Bucharest, winter at midnight
            (utc(2027, 1, 31, 22), 28 * 86400),  # midnight on 1 February, then 28 days
            (utc(2027, 2, 28, 21, 59, 59), 1),
            (utc(2027, 5, 31, 20, 0), 3600),  # 23:00 summer time
            (utc(2027, 8, 31, 20, 59, 30), 30),
        ]
        for moment, seconds in cases:
            with self.subTest(moment=moment):
                self.assertEqual(seconds_left_in_season(moment), seconds)

    def test_the_order_changes_with_the_hour_in_romania(self):
        self.assertEqual(hour_seed(utc(2026, 12, 8, 10, 59)), '2026120812')
        self.assertEqual(hour_seed(utc(2026, 12, 8, 11, 0)), '2026120813')

    def test_a_batch_takes_night_pictures_in_proportion_and_at_least_15(self):
        self.assertEqual(batch_shares(60, 50), (27, 23))
        self.assertEqual(batch_shares(18, 70), (15, 35))  # 10 in proportion
        self.assertEqual(batch_shares(10, 20), (10, 20))  # a small pool comes whole
        # Two batches' worth: never more than half of a kind, so no picture comes in two batches in a row.
        self.assertEqual(batch_shares(20, 180), (10, 40))


class SeasonFillTests(SimpleTestCase):
    """A season with too few pictures by day or by night borrows the best fitting ones of other seasons."""

    def test_a_season_with_enough_by_day_and_by_night_keeps_to_its_own(self):
        own = (make(40, 'winter', 'night', 'Snowy forest') + make(20, 'any', 'night')
               + make(PICTURES_FLOOR, 'winter', 'day', 'Snowy hill'))
        others = make(30, 'autumn', 'night', 'Moon over a lake') + make(30, 'autumn', 'day', 'Mountain lake')

        self.assertEqual(filled(own + others, 'winter'), own)

    def test_a_short_night_is_topped_up_though_the_season_has_enough_pictures_in_all(self):
        own = make(20, 'winter', 'night', 'Snowy forest') + make(100, 'winter', 'day', 'Snowy hill')
        others = make(80, 'autumn', 'night', 'Moon over a lake') + make(80, 'autumn', 'day', 'Mountain lake')

        pool = filled(own + others, 'winter')

        self.assertEqual(pool[:len(own)], own)
        self.assertEqual((shown(pool, 'night'), shown(pool, 'day')), (PICTURES_FLOOR, 100))

    def test_a_picture_for_any_hour_counts_by_day_and_by_night(self):
        own = make(30, 'summer', 'any', 'Sunflower field')
        others = make(50, 'spring', 'night', 'Moon over a lake') + make(50, 'spring', 'day', 'Mountain lake')

        pool = filled(own + others, 'summer')

        self.assertEqual((shown(pool, 'night'), shown(pool, 'day'), len(pool)), (60, 60, 90))

    def test_never_a_scene_of_other_seasons_only(self):
        off_season = {
            'winter': [('summer', 'Pebble beach', ()), ('summer', 'Sunflower field', ()),
                       ('spring', 'Cherry blossoms', ()), ('spring', 'Light through clouds', ['pasti']),
                       ('autumn', 'Autumn leaves on a lake', ()), ('summer', 'Green meadow at dusk', ())],
            'summer': [('winter', 'Snowy forest', ()), ('winter', 'Frozen lake', ()),
                       ('winter', 'Lake at dusk', ['craciun']), ('spring', 'Tulip field', ()),
                       ('autumn', 'Bare trees in fog', ()), ('autumn', 'Golden larches', ())],
        }
        for season, scenes in off_season.items():
            with self.subTest(season=season):
                own = make(10, season, 'night')
                off = [make(1, other, 'night', description, categories)[0]
                       for other, description, categories in scenes]
                skies = make(5, 'spring' if season == 'summer' else 'autumn', 'night', 'Moon over a lake')

                self.assertEqual(filled(own + off + skies, season), own + skies)

    def test_the_best_fitting_stand_ins_come_first(self):
        own = make(PICTURES_FLOOR - 4, 'winter', 'night', 'Snowy forest')
        summer_sky = make(1, 'summer', 'night', 'Milky Way over a lake')
        spring_sky = make(1, 'spring', 'night', 'Moon over the hills')
        bare_trees = make(1, 'autumn', 'night', 'Bare trees in blue fog')
        autumn_sky = make(1, 'autumn', 'night', 'Starry sky over a lake')
        another_summer_sky = make(1, 'summer', 'night', 'Stars over the sea')

        pool = filled(own + summer_sky + spring_sky + bare_trees + autumn_sky + another_summer_sky, 'winter')

        # Bare trees show winter's look; then the neutral skies of the neighbouring seasons, in admin order;
        # then the opposite season's.
        self.assertEqual(pool[len(own):], bare_trees + spring_sky + autumn_sky + summer_sky)


@override_settings(CACHES=LOCMEM_CACHE, DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR)
class SeasonBatchTests(TestCase):
    """With ?season= and ?batch=: the season's pictures, 50 at a time, a new order every hour."""

    def setUp(self):
        cache.clear()

    def batch(self, number, seed='7', season='winter', **params):
        response = self.client.get(API, {'season': season, 'batch': number, 'seed': seed, **params})
        self.assertEqual(response.status_code, 200)
        return response.json()

    def walk(self, seed='7'):
        first = self.batch(0, seed)
        return [first] + [self.batch(number, seed) for number in range(1, first['batches'])]

    def add_winter_pool(self):
        """110 pictures for winter (60 night, 50 day), and summer ones it must never show, not even to fill it."""
        add_pictures(60, season='winter', time_of_day='night')
        add_pictures(30, season='winter')
        add_pictures(20, time_of_day='any')
        add_pictures(25, season='summer', description='Sunflower field')
        add_pictures(25, season='summer', time_of_day='night', description='Fireflies over a beach')

    def test_a_batch_brings_50_pictures_of_the_season_by_day_and_by_night(self):
        self.add_winter_pool()

        for answer in self.walk()[:-1]:
            self.assertEqual(len(answer['images']), 50)
            self.assertEqual({image['season'] for image in answer['images']}, {'winter', 'any'})
            nights = sum(image['time_of_day'] == 'night' for image in answer['images'])
            self.assertGreaterEqual(nights, 15)
            self.assertEqual(answer['total'], 110)
            self.assertEqual(answer['season'], 'winter')

    def test_consecutive_batches_never_share_a_picture_and_walk_the_whole_pool(self):
        self.add_winter_pool()

        walk = self.walk()

        self.assertEqual([answer['batch'] for answer in walk], [0, 1, 2])
        self.assertEqual([answer['next_batch'] for answer in walk], [1, 2, 0])
        for before, after in zip(walk, walk[1:]):
            self.assertFalse(ids(before) & ids(after))
        winter = set(BackgroundImage.objects.filter(season__in=['winter', 'any']).values_list('id', flat=True))
        self.assertEqual(set().union(*map(ids, walk)), winter)

    def test_after_the_last_batch_the_walk_starts_over(self):
        self.add_winter_pool()

        again = self.batch(3)

        self.assertEqual(again['batch'], 0)
        self.assertEqual(again['images'], self.batch(0)['images'])

    def test_the_seed_keeps_one_order_and_another_seed_gives_another(self):
        self.add_winter_pool()

        self.assertEqual(self.batch(1, seed='7')['images'], self.batch(1, seed='7', other='x')['images'])
        self.assertNotEqual(self.batch(1, seed='7')['images'], self.batch(1, seed='8')['images'])

    def test_without_a_seed_the_hour_orders_them_and_is_sent_back(self):
        add_pictures(3, season='winter')
        with patch.object(background_images.timezone, 'now', return_value=utc(2026, 12, 8, 10, 15)):
            answer = self.client.get(API, {'season': 'current', 'batch': '0'}).json()

        self.assertEqual(answer['seed'], '2026120812')
        self.assertEqual(answer['season'], 'winter')

    def test_current_is_the_season_of_today(self):
        add_pictures(2, season='winter', description='Snowy forest')
        add_pictures(3, season='summer')
        add_pictures(1)
        with patch.object(background_images.timezone, 'now', return_value=utc(2027, 7, 1, 12)):
            answer = self.batch(0, season='current')

        self.assertEqual(answer['season'], 'summer')
        self.assertEqual(Counter(image['season'] for image in answer['images']), {'summer': 3, 'any': 1})

    def test_a_small_pool_comes_whole_in_one_batch(self):
        add_pictures(8, season='winter', time_of_day='night')
        add_pictures(4, season='winter')

        answer = self.batch(0)

        self.assertEqual(len(answer['images']), 12)
        self.assertEqual((answer['batches'], answer['next_batch']), (1, 0))

    def test_unknown_values_fall_back_to_today_the_first_batch_and_the_hour(self):
        add_pictures(2, season='autumn')
        with patch.object(background_images.timezone, 'now', return_value=utc(2026, 10, 1, 9)):
            answer = self.batch('x', seed='not-a-seed', season='monsoon')

        self.assertEqual((answer['season'], answer['batch'], answer['seed']), ('autumn', 0, '2026100112'))

    def test_is_cached_an_hour_by_everyone(self):
        with patch.object(background_images.timezone, 'now', return_value=utc(2026, 12, 8, 10)):
            response = self.client.get(API, {'season': 'winter', 'batch': 0})

        self.assertIn('public', response['Cache-Control'])
        self.assertIn('max-age=3600', response['Cache-Control'])
        self.assertEqual(response['Access-Control-Allow-Origin'], '*')

    def test_the_pool_is_kept_an_hour_on_the_server(self):
        add_pictures(5, season='winter')
        self.assertEqual(self.batch(0)['total'], 5)
        add_pictures(1, season='winter', time_of_day='night')

        with CaptureQueriesContext(connection) as queries:
            total = self.batch(0, seed='8')['total']

        self.assertEqual(total, 5)
        self.assertFalse([q for q in queries.captured_queries if 'background_images' in q['sql']])
        cache.clear()
        self.assertEqual(self.batch(0, seed='9')['total'], 6)


@override_settings(CACHES=LOCMEM_CACHE, DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR)
class FilledSeasonApiTests(TestCase):
    """A winter short of night pictures, topped up in both forms of the list."""

    def setUp(self):
        cache.clear()
        add_pictures(40, season='winter', time_of_day='night', description='Snowy forest at night')
        add_pictures(10, time_of_day='night')
        add_pictures(PICTURES_FLOOR, season='winter', description='Snowy hill')
        add_pictures(30, season='autumn', time_of_day='night', description='Moon over a misty lake')
        add_pictures(30, season='autumn', description='Autumn leaves')
        add_pictures(30, season='summer', time_of_day='night', description='Fireflies over a beach')
        borrowed = BackgroundImage.objects.filter(season='autumn', time_of_day='night').order_by('id')[:10]
        self.pool = set(BackgroundImage.objects.filter(season__in=['winter', 'any']).values_list('id', flat=True))
        self.pool |= {image.id for image in borrowed}

    def test_the_apps_in_the_stores_get_the_season_topped_up_to_the_floor_by_night(self):
        with patch.object(background_images.timezone, 'now', return_value=utc(2026, 12, 8, 10)):
            images = self.client.get(API, {'timestamp': '1765152000'}).json()['images']

        self.assertEqual(Counter((image['season'], image['time_of_day']) for image in images), {
            ('winter', 'night'): 40, ('any', 'night'): 10, ('autumn', 'night'): 10, ('winter', 'day'): 60,
        })
        self.assertEqual({image['id'] for image in images}, self.pool)

    def test_the_batches_walk_the_filled_pool_in_one_order_for_a_seed(self):
        def walk(seed):
            first = self.client.get(API, {'season': 'winter', 'batch': 0, 'seed': seed}).json()
            return [first] + [self.client.get(API, {'season': 'winter', 'batch': number, 'seed': seed}).json()
                              for number in range(1, first['batches'])]

        batches = walk('7')

        self.assertEqual(set().union(*map(ids, batches)), self.pool)
        self.assertEqual([answer['total'] for answer in batches], [120] * 3)
        for before, after in zip(batches, batches[1:]):
            self.assertFalse(ids(before) & ids(after))
        cache.clear()
        self.assertEqual([answer['images'] for answer in walk('7')], [answer['images'] for answer in batches])


@override_settings(CACHES=LOCMEM_CACHE, DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR)
class SeedTests(TestCase):
    def seed(self):
        call_command('seed_background_images', stdout=open('/dev/null', 'w'))

    def test_the_seed_brings_40_pictures_for_each_season_by_day_and_by_night(self):
        counts = Counter((entry['season'], entry['time_of_day']) for entry in SEED_ENTRIES)
        for season in ('winter', 'spring', 'summer', 'autumn'):
            for time_of_day in ('day', 'night'):
                self.assertGreaterEqual(counts[season, time_of_day], 40, (season, time_of_day))

    def test_with_the_seed_every_season_has_its_floor_by_day_and_by_night_without_other_seasons(self):
        for season in ('winter', 'spring', 'summer', 'autumn'):
            pool = [entry for entry in SEED_ENTRIES if entry['season'] in (season, 'any')]
            for time_of_day in ('day', 'night'):
                self.assertGreaterEqual(shown(pool, time_of_day), PICTURES_FLOOR, (season, time_of_day))

    def test_from_the_seed_a_short_winter_night_borrows_bare_trees_and_skies_never_snow_flowers_or_beaches(self):
        cache.clear()
        self.seed()
        BackgroundImage.objects.filter(season='winter', time_of_day='night').exclude(
            id__in=BackgroundImage.objects.filter(season='winter', time_of_day='night').order_by('id')[:13],
        ).update(enabled=False)

        pool = background_images.season_pool('winter')

        borrowed = [image for image in pool if image['season'] not in ('winter', 'any')]
        self.assertEqual(shown(pool, 'night'), PICTURES_FLOOR)
        self.assertEqual(len(borrowed), PICTURES_FLOOR - 13 - 27)
        self.assertTrue(all('bare' in image['description'].lower() for image in borrowed[:7]))
        for image in borrowed:
            with self.subTest(image['description']):
                self.assertEqual(image['time_of_day'], 'night')
                self.assertIn(image['season'], ('autumn', 'spring'))
                self.assertNotRegex(image['description'].lower(),
                                    r'snow|blossom|flower|meadow|grass|beach|sunflower|lavender|autumn|foliage')
                self.assertFalse({'craciun', 'pasti'} & set(image['categories']))

    def test_the_seed_has_only_free_unsplash_pictures_with_their_credit(self):
        urls = [entry['image_url'] for entry in SEED_ENTRIES]
        self.assertEqual(len(urls), len(set(urls)))
        for entry in SEED_ENTRIES:
            with self.subTest(entry['image_url']):
                self.assertRegex(entry['image_url'], r'^https://images\.unsplash\.com/photo-[0-9a-f]+-[0-9a-f]+$')
                self.assertTrue(entry['source_url'].startswith('https://unsplash.com/photos/'))
                self.assertTrue(entry['photographer'] and entry['description'] and entry['categories'])

    def test_seed_loads_every_picture_and_keeps_a_disabled_one_disabled(self):
        self.seed()
        self.assertEqual(BackgroundImage.objects.count(), len(SEED_ENTRIES))
        self.assertTrue(BackgroundImage.objects.filter(time_of_day='night', season='winter').exists())
        first = BackgroundImage.objects.order_by('id').first()
        first.enabled = False
        first.save()

        self.seed()

        self.assertEqual(BackgroundImage.objects.count(), len(SEED_ENTRIES))
        first.refresh_from_db()
        self.assertFalse(first.enabled)

    def test_the_seed_keeps_an_editors_season_and_gives_one_to_a_picture_from_before_seasons(self):
        self.seed()
        winter = list(BackgroundImage.objects.filter(season='winter').order_by('id')[:2])
        BackgroundImage.objects.filter(id=winter[0].id).update(season='summer', time_of_day='day')
        BackgroundImage.objects.filter(id=winter[1].id).update(season='any')

        self.seed()

        winter[0].refresh_from_db()
        winter[1].refresh_from_db()
        self.assertEqual((winter[0].season, winter[0].time_of_day), ('summer', 'day'))
        self.assertEqual(winter[1].season, 'winter')


@override_settings(CACHES=LOCMEM_CACHE, DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR)
class SeasonAdminTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_superuser(email='admin@example.com', password='x'))

    def test_editors_filter_the_pictures_by_season_and_change_it(self):
        snow = BackgroundImage.objects.create(image_url='https://images.unsplash.com/photo-s',
                                              description='Snowy-pines-xyz', season='winter')
        BackgroundImage.objects.create(image_url='https://images.unsplash.com/photo-f',
                                       description='Sunflower-plain-xyz', season='summer')

        winter = self.client.get(reverse('admin:radio_crestin_backgroundimage_changelist'),
                                 {'season__exact': 'winter'})
        response = self.client.post(reverse('admin:radio_crestin_backgroundimage_change', args=[snow.id]), {
            'image_url': snow.image_url, 'time_of_day': 'day', 'season': 'spring', 'enabled': 'on',
            'description': 'Snowy-pines-xyz', 'photographer': '', 'source_url': '',
        })

        self.assertContains(winter, 'Snowy-pines-xyz')
        self.assertNotContains(winter, 'Sunflower-plain-xyz')
        self.assertEqual(response.status_code, 302)
        snow.refresh_from_db()
        self.assertEqual(snow.season, 'spring')
