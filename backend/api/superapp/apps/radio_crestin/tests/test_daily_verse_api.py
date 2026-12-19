"""The TV apps' verse of the day: which verse a day gets, until when, and its cache."""
import re
from datetime import date, datetime, timedelta, timezone as dt_timezone
from unittest import mock

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings

from ..models import DailyVerse
from ..services.daily_verse import ROMANIA, next_midnight, seconds_until_next_verse, verse_for

LOCMEM_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}


def in_romania(*args):
    return datetime(*args, tzinfo=ROMANIA)


@override_settings(CACHES=LOCMEM_CACHE,
                   DEBUG_TOOLBAR_CONFIG={"SHOW_TOOLBAR_CALLBACK": lambda request: False})
class DailyVerseApiTests(TestCase):
    def setUp(self):
        # The site-wide page cache keys on the URL: one test's answer must not reach the next.
        cache.clear()

    def get(self, now, url='/api/v1/daily-verse/'):
        with mock.patch('django.utils.timezone.now', return_value=now.astimezone(dt_timezone.utc)):
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return response

    def make_pool(self, count):
        return [DailyVerse.objects.create(reference=f'Psalmii {n}:1', text=f'Text {n}') for n in range(1, count + 1)]

    def test_a_pinned_verse_shows_on_its_day(self):
        self.make_pool(3)
        DailyVerse.objects.create(
            reference='Ioan 3:16', text='Fiindcă atât de mult a iubit Dumnezeu lumea', date=date(2026, 12, 6),
            image_url='https://cdn.example.com/ioan.jpg',
        )

        body = self.get(in_romania(2026, 12, 6, 12, 0)).json()

        self.assertEqual(body['verse'], {
            'reference': 'Ioan 3:16',
            'text': 'Fiindcă atât de mult a iubit Dumnezeu lumea',
            'translation': 'RCCV',
            'image_url': 'https://cdn.example.com/ioan.jpg',
            'date': '2026-12-06',
        })
        self.assertEqual(body['valid_until'], '2026-12-07T00:00:00+02:00')

    def test_a_disabled_pinned_verse_gives_way_to_the_pool(self):
        self.make_pool(1)
        DailyVerse.objects.create(reference='Ioan 3:16', text='...', date=date(2026, 12, 6), enabled=False)

        verse = self.get(in_romania(2026, 12, 6, 12, 0)).json()['verse']

        self.assertEqual(verse['reference'], 'Psalmii 1:1')
        self.assertIsNone(verse['image_url'])

    def test_the_day_is_the_day_in_romania(self):
        DailyVerse.objects.create(reference='Ioan 3:16', text='...', date=date(2026, 12, 7))

        # 22:30 UTC on the 6th is half past midnight on the 7th in Bucharest.
        body = self.get(datetime(2026, 12, 6, 22, 30, tzinfo=dt_timezone.utc)).json()

        self.assertEqual(body['verse']['reference'], 'Ioan 3:16')
        self.assertEqual(body['verse']['date'], '2026-12-07')
        self.assertEqual(body['valid_until'], '2026-12-08T00:00:00+02:00')

    def test_a_day_the_feed_had_nothing_for_yet_shows_yesterdays_verse_for_15_minutes(self):
        self.make_pool(3)
        DailyVerse.objects.create(
            reference='1 Timotei 4:12', text='Nimeni să nu-ţi dispreţuiască tinereţea', translation='Cornilescu',
            date=date(2026, 12, 7),
        )

        response = self.get(in_romania(2026, 12, 8, 0, 0, 5, 123456))
        body = response.json()

        self.assertEqual(body['verse']['reference'], '1 Timotei 4:12')
        self.assertEqual(body['verse']['translation'], 'Cornilescu')
        self.assertEqual(body['verse']['date'], '2026-12-08')
        # Whole seconds: Apple TV's ISO8601DateFormatter reads no fractions.
        self.assertEqual(body['valid_until'], '2026-12-08T00:15:05+02:00')
        self.assertEqual(response['Cache-Control'], 'public, max-age=899, stale-if-error=86400')

    def test_once_the_nights_fetch_stored_the_days_verse_it_is_kept_until_midnight(self):
        DailyVerse.objects.create(reference='1 Timotei 4:12', text='...', date=date(2026, 12, 7))
        stand_in = self.get(in_romania(2026, 12, 8, 0, 30))
        DailyVerse.objects.create(reference='Filipeni 1:21', text='...', date=date(2026, 12, 8))
        cache.clear()

        body = self.get(in_romania(2026, 12, 8, 1, 0, 20)).json()

        self.assertEqual(stand_in.json()['valid_until'], '2026-12-08T00:45:00+02:00')
        self.assertEqual(stand_in['Cache-Control'], 'public, max-age=900, stale-if-error=86400')
        self.assertEqual(body['verse']['reference'], 'Filipeni 1:21')
        self.assertEqual(body['valid_until'], '2026-12-09T00:00:00+02:00')

    def test_a_stand_in_never_outlives_its_day(self):
        self.make_pool(1)
        body = self.get(in_romania(2026, 12, 8, 23, 50)).json()
        self.assertEqual(body['valid_until'], '2026-12-09T00:00:00+02:00')

    def test_after_two_days_without_the_site_our_own_verses_take_over(self):
        pool = self.make_pool(3)
        DailyVerse.objects.create(reference='Matei 6:33', text='...', date=date(2026, 12, 6))

        verse = self.get(in_romania(2026, 12, 8, 9, 0)).json()['verse']

        self.assertIn(verse['reference'], {own.reference for own in pool})

    def test_todays_verse_wins_over_yesterdays(self):
        DailyVerse.objects.create(reference='Matei 6:33', text='...', date=date(2026, 12, 7))
        DailyVerse.objects.create(reference='Ioan 3:16', text='...', date=date(2026, 12, 8))
        self.assertEqual(self.get(in_romania(2026, 12, 8, 0, 0, 1)).json()['verse']['reference'], 'Ioan 3:16')

    def test_no_verses_gives_null_asked_again_in_15_minutes(self):
        body = self.get(in_romania(2026, 12, 6, 12, 0)).json()
        self.assertIsNone(body['verse'])
        self.assertEqual(body['valid_until'], '2026-12-06T12:15:00+02:00')

    def test_the_pool_pick_is_the_same_all_day_and_changes_with_the_day(self):
        pool = self.make_pool(3)
        DailyVerse.objects.create(reference='Romani 8:28', text='...', enabled=False)
        DailyVerse.objects.create(reference='Ioan 3:16', text='...', date=date(2027, 1, 1))
        day = date(2026, 12, 6)

        self.assertEqual(verse_for(day), verse_for(day))
        self.assertNotEqual(verse_for(day), verse_for(day + timedelta(days=1)))
        picks = {verse_for(day + timedelta(days=n)) for n in range(3)}
        self.assertEqual(picks, set(pool))

    def test_the_morning_and_evening_answers_match(self):
        self.make_pool(5)
        morning = self.get(in_romania(2026, 12, 6, 0, 0, 1)).json()
        cache.clear()
        evening = self.get(in_romania(2026, 12, 6, 23, 59, 59)).json()
        self.assertEqual(morning['verse'], evening['verse'])

    def test_valid_until_is_the_next_midnight_in_romania_across_summer_time(self):
        # Summer time starts on 29 March 2026 at 03:00 and ends on 25 October 2026 at 04:00.
        self.assertEqual(next_midnight(date(2026, 3, 28)).isoformat(), '2026-03-29T00:00:00+02:00')
        self.assertEqual(next_midnight(date(2026, 3, 29)).isoformat(), '2026-03-30T00:00:00+03:00')
        self.assertEqual(next_midnight(date(2026, 10, 24)).isoformat(), '2026-10-25T00:00:00+03:00')
        self.assertEqual(next_midnight(date(2026, 10, 25)).isoformat(), '2026-10-26T00:00:00+02:00')
        # Those two days last 23 and 25 hours.
        self.assertEqual(seconds_until_next_verse(in_romania(2026, 3, 29, 0, 0)), 23 * 3600)
        self.assertEqual(seconds_until_next_verse(in_romania(2026, 10, 25, 0, 0)), 25 * 3600)

    def test_is_cached_by_everyone_until_midnight(self):
        DailyVerse.objects.create(reference='Ioan 3:16', text='...', date=date(2026, 12, 6))
        response = self.get(in_romania(2026, 12, 6, 23, 0))
        self.assertEqual(response['Cache-Control'], 'public, max-age=3600, stale-if-error=86400')
        self.assertEqual(response['Access-Control-Allow-Origin'], '*')

    def test_max_age_never_drops_below_a_minute(self):
        response = self.get(in_romania(2026, 12, 6, 23, 59, 30))
        max_age = int(re.search(r'max-age=(\d+)', response['Cache-Control']).group(1))
        self.assertEqual(max_age, 60)

    def test_the_page_cache_does_not_keep_yesterdays_verse(self):
        DailyVerse.objects.create(reference='Ioan 3:16', text='...', date=date(2026, 12, 6))
        DailyVerse.objects.create(reference='Romani 8:28', text='...', date=date(2026, 12, 7))

        before = self.get(in_romania(2026, 12, 6, 23, 59, 50)).json()
        after = self.get(in_romania(2026, 12, 7, 0, 0, 10)).json()

        self.assertEqual(before['verse']['reference'], 'Ioan 3:16')
        self.assertEqual(after['verse']['reference'], 'Romani 8:28')

    def test_seed_loads_a_verse_a_day_and_keeps_admin_choices(self):
        call_command('seed_daily_verses', stdout=open('/dev/null', 'w'))
        self.assertEqual(DailyVerse.objects.count(), 366)
        john = DailyVerse.objects.get(reference='Ioan 3:16')
        self.assertTrue(john.text.startswith('Fiindcă atât de mult a iubit Dumnezeu lumea'))
        self.assertEqual(john.translation, 'RCCV')
        john.enabled = False
        john.date = date(2026, 12, 25)
        john.text = 'edited'
        john.save()

        call_command('seed_daily_verses', stdout=open('/dev/null', 'w'))

        self.assertEqual(DailyVerse.objects.count(), 366)
        john.refresh_from_db()
        self.assertFalse(john.enabled)
        self.assertEqual(john.date, date(2026, 12, 25))
        self.assertTrue(john.text.startswith('Fiindcă'))

    def test_a_timestamp_to_step_past_caches_is_ignored(self):
        DailyVerse.objects.create(reference='Ioan 3:16', text='...', date=date(2026, 12, 6))
        body = self.get(in_romania(2026, 12, 6, 9, 0), '/api/v1/daily-verse/?timestamp=2026-12-06').json()
        self.assertEqual(body['verse']['reference'], 'Ioan 3:16')
