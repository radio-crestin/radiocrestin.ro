"""The nightly fetch of versete-biblice.ro's verses of the day.

Fixtures in fixtures/versete_biblice/, saved from the site on 2026-12-08:
- daily_verses_none_2026-12-08.json, daily_verse_not_found_2026-12-08.json: its answers that day, as is.
  The site had no verse of the day scheduled for any date then.
- daily_verses_2026-12-08_to_11.json: so the four days are the site's own passage answers
  (/api/v1/bible/vdcc/passage), wrapped as its daily-verses endpoint wraps a scheduled day
  ({date, reference, verses}, src/services/daily-verses.service.ts in radio-crestin/versete-biblice.ro).
"""
import json
from datetime import date, datetime, timedelta, timezone as dt_timezone
from io import StringIO
from pathlib import Path
from unittest import mock

import requests
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django_celery_beat.models import CrontabSchedule

from ..models import DailyVerse
from ..services import daily_verse_sync
from ..services.daily_verse import ROMANIA, verse_for
from ..tasks.sync_daily_verses import is_nightly_hour, sync_daily_verses

FIXTURES = Path(__file__).parent / 'fixtures' / 'versete_biblice'


def fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding='utf-8'))


FOUR_DAYS = fixture('daily_verses_2026-12-08_to_11.json')
NO_DAYS = fixture('daily_verses_none_2026-12-08.json')


def site_answers(answer):
    response = mock.Mock()
    response.json.return_value = answer
    return mock.patch.object(daily_verse_sync.requests, 'get', return_value=response)


def site_down():
    return mock.patch.object(
        daily_verse_sync.requests, 'get', side_effect=requests.ConnectionError('versete-biblice.ro is down'))


class SiteAnswerParserTests(TestCase):
    def test_reads_the_sites_reference_text_and_translation_as_is(self):
        matthew, john, romans, samuel = daily_verse_sync.parse(FOUR_DAYS)

        self.assertEqual(matthew, daily_verse_sync.SiteVerse(
            date=date(2026, 12, 8),
            reference='Matei 6:33',
            book='Matei', chapter=6, verse_start=33, verse_end=33,
            # Letter for letter: the site writes ţ and ş with a cedilla.
            text='Căutaţi mai întâi Împărăţia lui Dumnezeu şi neprihănirea Lui, '
                 'şi toate aceste lucruri vi se vor da pe deasupra.',
            translation='VDCC',
            source_url='https://versete-biblice.ro/api/v1/bible/daily-verse?bibleTranslationSlug=vdcc&date=2026-12-08',
        ))
        self.assertEqual((john.reference, john.verse_start, john.verse_end), ('Ioan 3:16-17', 16, 17))
        self.assertEqual(
            john.text,
            'Fiindcă atât de mult a iubit Dumnezeu lumea, că a dat pe singurul Lui Fiu, pentru ca oricine crede '
            'în El să nu piară, ci să aibă viaţa veşnică. Dumnezeu, în adevăr, n-a trimis pe Fiul Său în lume ca '
            'să judece lumea, ci ca lumea să fie mântuită prin El.',
        )
        self.assertEqual(samuel.reference, '1 Samuel 3:10')

    def test_a_passage_into_the_next_chapter_keeps_the_sites_reference(self):
        romans = daily_verse_sync.parse(FOUR_DAYS)[2]
        self.assertEqual(romans.reference, 'Romani 7:25 - 8:1')
        self.assertEqual((romans.book, romans.chapter, romans.verse_start, romans.verse_end), ('Romani', 7, 25, None))

    def test_a_passage_across_books_names_both(self):
        verses = [
            {'bookSlug': 'ruth', 'bookName': 'Rut', 'chapter': 4, 'verse': 22, 'text': 'a'},
            {'bookSlug': '1-samuel', 'bookName': '1 Samuel', 'chapter': 1, 'verse': 1, 'text': 'b'},
        ]
        self.assertEqual(daily_verse_sync.reference(verses), 'Rut 4:22 - 1 Samuel 1:1')

    def test_the_sites_empty_answer_has_no_verses(self):
        self.assertEqual(daily_verse_sync.parse(NO_DAYS), [])

    def test_a_day_without_text_in_our_translation_is_skipped(self):
        answer = {**FOUR_DAYS, 'dailyVerses': [{'date': '2026-12-12', 'reference': 'Psalms 23:1', 'verses': []}]}
        self.assertEqual(daily_verse_sync.parse(answer), [])

    def test_an_answer_that_is_not_verses_is_an_error_not_an_empty_day(self):
        for answer in (fixture('daily_verse_not_found_2026-12-08.json'), {'success': True}, ['?'],
                       {**FOUR_DAYS, 'dailyVerses': [{'date': '2026-12-08', 'verses': [{'text': 'x'}]}]}):
            with self.subTest(answer=answer), self.assertRaises(daily_verse_sync.SiteAnswerError):
                daily_verse_sync.parse(answer)


class DailyVerseSyncTests(TestCase):
    def test_asks_for_today_and_the_next_7_days_in_vdcc_as_radio_crestin(self):
        with site_answers(FOUR_DAYS) as get:
            daily_verse_sync.sync(date(2026, 12, 8))

        self.assertEqual(get.call_args.kwargs['params'], {
            'bibleTranslationSlug': 'vdcc', 'startDate': '2026-12-08', 'endDate': '2026-12-15',
        })
        self.assertTrue(get.call_args.kwargs['headers']['User-Agent'].startswith('RadioCrestin/'))

    def test_stores_each_day_as_the_site_gives_it(self):
        with site_answers(FOUR_DAYS):
            daily_verse_sync.sync(date(2026, 12, 8))

        day = DailyVerse.objects.get(date=date(2026, 12, 9))
        self.assertEqual(
            (day.reference, day.book, day.chapter, day.verse_start, day.verse_end, day.translation),
            ('Ioan 3:16-17', 'Ioan', 3, 16, 17, 'VDCC'),
        )
        self.assertTrue(day.text.startswith('Fiindcă atât de mult a iubit Dumnezeu lumea'))
        self.assertEqual(
            day.source_url,
            'https://versete-biblice.ro/api/v1/bible/daily-verse?bibleTranslationSlug=vdcc&date=2026-12-09',
        )
        self.assertEqual(verse_for(date(2026, 12, 8)).reference, 'Matei 6:33')

    def test_running_again_updates_the_same_days_and_keeps_their_picture_and_choice(self):
        with site_answers(FOUR_DAYS):
            daily_verse_sync.sync(date(2026, 12, 8))
        DailyVerse.objects.filter(date=date(2026, 12, 9)).update(
            image_url='https://cdn.example.com/ioan.jpg', enabled=False)
        changed = json.loads(json.dumps(FOUR_DAYS))
        changed['dailyVerses'][1]['verses'] = changed['dailyVerses'][0]['verses']
        with site_answers(FOUR_DAYS):
            daily_verse_sync.sync(date(2026, 12, 8))
        with site_answers(changed):
            daily_verse_sync.sync(date(2026, 12, 8))

        self.assertEqual(DailyVerse.objects.count(), 4)
        day = DailyVerse.objects.get(date=date(2026, 12, 9))
        self.assertEqual(day.reference, 'Matei 6:33')
        self.assertEqual((day.image_url, day.enabled), ('https://cdn.example.com/ioan.jpg', False))

    def test_a_day_may_repeat_one_of_our_own_verses(self):
        DailyVerse.objects.create(reference='Ioan 3:16-17', text='Our text')
        with site_answers(FOUR_DAYS):
            daily_verse_sync.sync(date(2026, 12, 8))
        self.assertEqual(DailyVerse.objects.filter(reference='Ioan 3:16-17').count(), 2)

    def test_days_the_site_has_no_verse_for_keep_our_own(self):
        own = DailyVerse.objects.create(reference='Psalmii 23:1', text='Domnul este Păstorul meu')
        with site_answers(NO_DAYS):
            self.assertEqual(daily_verse_sync.sync(date(2026, 12, 8)), [])
        self.assertEqual(verse_for(date(2026, 12, 8)), own)


def at(*args, tz=dt_timezone.utc):
    return mock.patch('django.utils.timezone.now', return_value=datetime(*args, tzinfo=tz))


class NightlyScheduleTests(TestCase):
    """At 01:00 in Romania, once a day, summer and winter."""

    entry = settings.CELERY_BEAT_SCHEDULE['sync-daily-verses']

    def test_the_beat_calls_it_at_22_and_23_utc_as_the_nightly_run(self):
        schedule = self.entry['schedule']
        self.assertEqual(self.entry['task'], 'superapp.apps.radio_crestin.tasks.sync_daily_verses.sync_daily_verses')
        self.assertEqual((schedule.hour, schedule.minute), ({22, 23}, {0}))
        self.assertEqual(self.entry['kwargs'], {'nightly': True})

    def test_the_beats_database_keeps_it_in_utc(self):
        # As the beat stores it (DatabaseScheduler), and reads it back with DJANGO_CELERY_BEAT_TZ_AWARE off.
        row = CrontabSchedule.from_schedule(self.entry['schedule'])
        row.save()
        row.refresh_from_db()
        self.assertEqual((row.hour, row.minute, str(row.timezone)), ('22,23', '0', 'UTC'))
        self.assertFalse(settings.DJANGO_CELERY_BEAT_TZ_AWARE)
        self.assertEqual(str(row.schedule.tz), 'UTC')

    def test_fetches_once_a_day_at_one_in_romania_all_year(self):
        runs = []
        moment = datetime(2026, 1, 1, tzinfo=dt_timezone.utc)
        while moment.year == 2026:
            if moment.hour in self.entry['schedule'].hour and is_nightly_hour(moment):
                runs.append(moment.astimezone(ROMANIA))
            moment += timedelta(hours=1)

        self.assertEqual(len(runs), 365)
        self.assertEqual({(run.hour, run.minute) for run in runs}, {(1, 0)})
        self.assertEqual(len({run.date() for run in runs}), 365)

    def test_the_call_that_is_not_one_in_romania_does_nothing(self):
        # December: 01:00 in Romania is 23:00 UTC; July: 22:00 UTC.
        with site_answers(FOUR_DAYS) as get:
            with at(2026, 12, 7, 22, 0):
                self.assertIn('skipped', sync_daily_verses.apply(kwargs={'nightly': True}).get())
            with at(2026, 7, 7, 23, 0):
                self.assertIn('skipped', sync_daily_verses.apply(kwargs={'nightly': True}).get())
            get.assert_not_called()
            with at(2026, 12, 7, 23, 0):
                result = sync_daily_verses.apply(kwargs={'nightly': True}).get()
            with at(2026, 7, 7, 22, 0):
                sync_daily_verses.apply(kwargs={'nightly': True}).get()

        self.assertEqual(get.call_count, 2)
        self.assertEqual(get.call_args_list[0].kwargs['params']['startDate'], '2026-12-08')
        self.assertEqual(get.call_args_list[1].kwargs['params']['startDate'], '2026-07-08')
        self.assertTrue(result['today_found'])
        self.assertEqual(result['synced'][0], '2026-12-08 Matei 6:33')

    def test_retries_while_the_site_is_down_and_keeps_what_it_had(self):
        DailyVerse.objects.create(reference='Ioan 3:16', text='...', date=date(2026, 12, 7))
        with site_down() as get, at(2026, 12, 7, 23, 0):
            outcome = sync_daily_verses.apply(kwargs={'nightly': True})

        self.assertIsInstance(outcome.result, requests.ConnectionError)
        self.assertEqual(get.call_count, 5)  # the first try and 4 retries
        self.assertEqual(verse_for(date(2026, 12, 8)).reference, 'Ioan 3:16')

    def test_a_retry_runs_after_the_nightly_hour(self):
        answers = [requests.ConnectionError('down'), mock.Mock(**{'json.return_value': FOUR_DAYS})]
        with mock.patch.object(daily_verse_sync.requests, 'get', side_effect=answers), at(2026, 12, 7, 23, 0):
            result = sync_daily_verses.apply(kwargs={'nightly': True}).get()
        self.assertEqual(len(result['synced']), 4)


class FetchDailyVersesCommandTests(TestCase):
    def run_command(self, *args):
        out = StringIO()
        call_command('fetch_daily_verses', *args, stdout=out)
        return out.getvalue()

    def test_fetches_today_in_romania_by_default(self):
        # 22:30 UTC on the 7th is the 8th in Romania.
        with site_answers(FOUR_DAYS) as get, at(2026, 12, 7, 22, 30):
            output = self.run_command()
        params = get.call_args.kwargs['params']
        self.assertEqual((params['startDate'], params['endDate']), ('2026-12-08', '2026-12-08'))
        self.assertIn('2026-12-08  Matei 6:33 (VDCC)', output)

    def test_a_backfill_says_which_days_the_site_has_nothing_for(self):
        with site_answers(NO_DAYS) as get:
            output = self.run_command('--date', '2026-12-01', '--days', '3')
        params = get.call_args.kwargs['params']
        self.assertEqual((params['startDate'], params['endDate']), ('2026-12-01', '2026-12-03'))
        self.assertIn('no verse for 3 day(s): 2026-12-01, 2026-12-02, 2026-12-03', output)

    def test_the_site_down_is_an_error(self):
        with site_down(), self.assertRaises(CommandError):
            self.run_command('--date', '2026-12-08')
