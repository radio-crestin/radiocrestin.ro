"""The nightly fetch of the WhatsApp groups' verse of the day (resursecrestine.ro's feed).

Fixtures in fixtures/resursecrestine/, the feed as it answered, byte for byte:
- versetul-zilei_2026-12-08.xml: on 2026-12-08 (the WhatsApp groups got Filipeni 1:21 that morning).
- versetul-zilei_2025-12-07.xml, versetul-zilei_2026-07-22.xml: the Wayback Machine's copies
  (web.archive.org/web/20251207155159id_/..., /20260722141622id_/...): a double space before the
  reference, and a quotation closing right before it.
"""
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
from ..tasks.sync_daily_verses import MAX_RETRIES, FeedNotUpdated, is_nightly_hour, sync_daily_verses

FIXTURES = Path(__file__).parent / 'fixtures' / 'resursecrestine'
DEC_8 = (FIXTURES / 'versetul-zilei_2026-12-08.xml').read_bytes()
DEC_7_2025 = (FIXTURES / 'versetul-zilei_2025-12-07.xml').read_bytes()
JUL_22 = (FIXTURES / 'versetul-zilei_2026-07-22.xml').read_bytes()
# What the WhatsApp groups got on 2026-12-08 (the sender's log), under "Versetul zilei 8 decembrie 2026:".
WHATSAPP_DEC_8 = ('Filipeni 1:21', 'Căci, pentru mine, a trăi este Hristos şi a muri este un câştig.')


def feed_answers(*bodies):
    responses = [mock.Mock(content=body) for body in bodies]
    return mock.patch.object(daily_verse_sync.requests, 'get', side_effect=responses)


def feed_down():
    return mock.patch.object(
        daily_verse_sync.requests, 'get', side_effect=requests.ConnectionError('resursecrestine.ro is down'))


def at(*args):
    return mock.patch('django.utils.timezone.now', return_value=datetime(*args, tzinfo=dt_timezone.utc))


class FeedParserTests(TestCase):
    def test_reads_the_verse_the_whatsapp_groups_got(self):
        verse = daily_verse_sync.parse(DEC_8, today=date(2026, 12, 8))

        self.assertEqual((verse.reference, verse.text), WHATSAPP_DEC_8)
        self.assertEqual(verse, daily_verse_sync.FeedVerse(
            date=date(2026, 12, 8),
            reference='Filipeni 1:21',
            book='Filipeni', chapter=1, verse_start=21, verse_end=21,
            # Letter for letter: the feed writes ş with a cedilla.
            text='Căci, pentru mine, a trăi este Hristos şi a muri este un câştig.',
            translation='Cornilescu',
            source_url='https://biblia.resursecrestine.ro/filipeni/1/21#versetul-21',
        ))

    def test_the_day_is_the_feeds_pubdate_not_the_day_of_the_fetch(self):
        verse = daily_verse_sync.parse(DEC_7_2025, today=date(2026, 12, 8))
        self.assertEqual(verse.date, date(2025, 12, 7))
        self.assertEqual(verse.reference, 'Psalmii 46:1')
        self.assertEqual(
            verse.text, 'Dumnezeu este adăpostul şi sprijinul nostru, un ajutor care nu lipseşte niciodată în nevoi.')

    def test_a_quotation_before_the_reference_stays_in_the_text(self):
        verse = daily_verse_sync.parse(JUL_22, today=date(2026, 7, 22))
        self.assertEqual(verse.reference, 'Isaia 35:4')
        self.assertTrue(verse.text.startswith('Spuneţi celor slabi de inimă: „Fiţi tari'))
        self.assertTrue(verse.text.endswith('El Însuşi va veni şi vă va mântui.”'))

    def test_splits_references_as_the_whatsapp_sender_does(self):
        # Its own test cases (versetul-zilei-whatsapp, src/content.test.ts).
        cases = [
            ('Dragostea este îndelung răbdătoare... 1 Corinteni 13:4-7',
             ('1 Corinteni', 13, 4, 7), 'Dragostea este îndelung răbdătoare...'),
            ('Bunătățile Domnului nu s-au sfârșit. Plangerile lui Ieremia 3:22',
             ('Plangerile lui Ieremia', 3, 22, 22), 'Bunătățile Domnului nu s-au sfârșit.'),
            ('Avem pace cu Dumnezeu prin Domnul nostru Isus Hristos Romani 5:1',
             ('Romani', 5, 1, 1), 'Avem pace cu Dumnezeu prin Domnul nostru Isus Hristos'),
            ('Dumnezeu este dragoste. 1 Ioan 4:8', ('1 Ioan', 4, 8, 8), 'Dumnezeu este dragoste.'),
            ('Domnul este partea mea. 1 Imparati 8:56', ('1 Imparati', 8, 56, 56), 'Domnul este partea mea.'),
        ]
        for raw, reference, text in cases:
            with self.subTest(raw=raw):
                self.assertEqual(daily_verse_sync.split_reference(raw), (reference, text))

    def test_capitalised_words_that_are_no_book_stay_in_the_text(self):
        raw = 'Așa vorbește Domnul Dumnezeu 3:16'
        self.assertEqual(daily_verse_sync.split_reference(raw), (None, raw))

    def test_without_a_trailing_reference_the_link_names_the_verse(self):
        feed = DEC_8.replace(b' Filipeni 1:21]]>', b']]>')
        verse = daily_verse_sync.parse(feed, today=date(2026, 12, 8))
        self.assertEqual((verse.reference, verse.text), WHATSAPP_DEC_8)

    def test_without_a_pubdate_the_verse_is_todays_as_whatsapp_assumes(self):
        feed = DEC_8.replace(b'<pubDate>2026-12-08T08:00:00Z</pubDate>', b'')
        self.assertEqual(daily_verse_sync.parse(feed, today=date(2026, 12, 9)).date, date(2026, 12, 9))

    def test_an_answer_without_a_verse_is_an_error(self):
        for body in (b'<html><title>Just a moment...</title></html>', b'', b'<rss><channel></channel></rss>'):
            with self.subTest(body=body), self.assertRaises(daily_verse_sync.SiteAnswerError):
                daily_verse_sync.parse(body, today=date(2026, 12, 8))


class DailyVerseSyncTests(TestCase):
    def test_asks_the_feed_as_radio_crestin(self):
        with feed_answers(DEC_8) as get:
            daily_verse_sync.sync(date(2026, 12, 8))
        self.assertEqual(get.call_args.args[0], 'https://www.resursecrestine.ro/xml/feed/versetul-zilei')
        self.assertTrue(get.call_args.kwargs['headers']['User-Agent'].startswith('RadioCrestin/'))

    def test_stores_the_verse_under_its_day(self):
        with feed_answers(DEC_8):
            daily_verse_sync.sync(date(2026, 12, 8))

        day = DailyVerse.objects.get(date=date(2026, 12, 8))
        self.assertEqual((day.reference, day.text), WHATSAPP_DEC_8)
        self.assertEqual((day.book, day.chapter, day.verse_start, day.verse_end), ('Filipeni', 1, 21, 21))
        self.assertEqual((day.translation, day.source_url),
                         ('Cornilescu', 'https://biblia.resursecrestine.ro/filipeni/1/21#versetul-21'))
        self.assertEqual(verse_for(date(2026, 12, 8)), day)

    def test_running_again_updates_the_same_day_and_keeps_its_picture_and_choice(self):
        with feed_answers(DEC_8):
            daily_verse_sync.sync(date(2026, 12, 8))
        DailyVerse.objects.filter(date=date(2026, 12, 8)).update(
            image_url='https://cdn.example.com/filipeni.jpg', enabled=False, text='edited')
        with feed_answers(DEC_8):
            daily_verse_sync.sync(date(2026, 12, 8))

        self.assertEqual(DailyVerse.objects.count(), 1)
        day = DailyVerse.objects.get(date=date(2026, 12, 8))
        self.assertEqual(day.text, WHATSAPP_DEC_8[1])
        self.assertEqual((day.image_url, day.enabled), ('https://cdn.example.com/filipeni.jpg', False))

    def test_a_day_may_repeat_one_of_our_own_verses(self):
        DailyVerse.objects.create(reference='Filipeni 1:21', text='Our text', translation='RCCV')
        with feed_answers(DEC_8):
            daily_verse_sync.sync(date(2026, 12, 8))
        self.assertEqual(DailyVerse.objects.filter(reference='Filipeni 1:21').count(), 2)


class NightlyScheduleTests(TestCase):
    """At 01:00 in Romania, once a day, summer and winter."""

    entry = settings.CELERY_BEAT_SCHEDULE['sync-daily-verses']

    def test_the_beat_calls_it_at_22_and_23_utc_as_the_nightly_run(self):
        schedule = self.entry['schedule']
        self.assertEqual(self.entry['task'], 'superapp.apps.radio_crestin.tasks.sync_daily_verses.sync_daily_verses')
        self.assertEqual((schedule.hour, schedule.minute), ({22, 23}, {0}))
        self.assertEqual(self.entry['kwargs'], {'nightly': True})

    def test_the_beats_database_keeps_it_in_utc(self):
        # As the beat stores it (DatabaseScheduler) and reads it back: DJANGO_CELERY_BEAT_TZ_AWARE is on (the tasks
        # app's default since v0.1), so the row's own time zone, UTC, decides when it runs.
        row = CrontabSchedule.from_schedule(self.entry['schedule'])
        row.save()
        row.refresh_from_db()
        self.assertEqual((row.hour, row.minute, str(row.timezone)), ('22,23', '0', 'UTC'))
        self.assertTrue(settings.DJANGO_CELERY_BEAT_TZ_AWARE)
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
        with feed_answers(DEC_8) as get:
            with at(2026, 12, 7, 22, 0):
                self.assertIn('skipped', sync_daily_verses.apply(kwargs={'nightly': True}).get())
            with at(2026, 7, 7, 23, 0):
                self.assertIn('skipped', sync_daily_verses.apply(kwargs={'nightly': True}).get())
            get.assert_not_called()
            with at(2026, 12, 7, 23, 0):
                result = sync_daily_verses.apply(kwargs={'nightly': True}).get()

        self.assertEqual(get.call_count, 1)
        self.assertEqual(result, {'success': True, 'synced': '2026-12-08 Filipeni 1:21'})


class RetryTests(TestCase):
    """Eager retries run at once: the tests do not wait the 20 minutes."""

    def test_retries_until_the_feed_shows_the_new_day(self):
        yesterday = DEC_8.replace(b'2026-12-08T08:00:00Z', b'2026-12-07T08:00:00Z')
        with feed_answers(yesterday, yesterday, DEC_8) as get, at(2026, 12, 7, 23, 0):
            result = sync_daily_verses.apply(kwargs={'nightly': True}).get()

        self.assertEqual(get.call_count, 3)
        self.assertEqual(result['synced'], '2026-12-08 Filipeni 1:21')
        self.assertEqual(sorted(DailyVerse.objects.values_list('date', flat=True)),
                         [date(2026, 12, 7), date(2026, 12, 8)])

    def test_retries_while_the_site_is_down_and_keeps_what_it_had(self):
        DailyVerse.objects.create(reference='1 Timotei 4:12', text='...', date=date(2026, 12, 7))
        with feed_down() as get, at(2026, 12, 7, 23, 0):
            outcome = sync_daily_verses.apply(kwargs={'nightly': True})

        self.assertIsInstance(outcome.result, requests.ConnectionError)
        self.assertEqual(get.call_count, MAX_RETRIES + 1)
        self.assertEqual(verse_for(date(2026, 12, 8)).reference, '1 Timotei 4:12')

    def test_gives_up_at_seven_if_the_feed_never_shows_the_new_day(self):
        yesterday = DEC_8.replace(b'2026-12-08T08:00:00Z', b'2026-12-07T08:00:00Z')
        with feed_answers(*[yesterday] * (MAX_RETRIES + 1)), at(2026, 12, 7, 23, 0):
            outcome = sync_daily_verses.apply(kwargs={'nightly': True})
        self.assertIsInstance(outcome.result, FeedNotUpdated)
        self.assertEqual(MAX_RETRIES * 20, 6 * 60)  # 01:00 to 07:00, before WhatsApp's 08:30

    def test_a_cloudflare_page_instead_of_the_feed_is_retried(self):
        page = b'<!DOCTYPE html><html><head><title>Just a moment...</title></head></html>'
        with feed_answers(page, DEC_8), at(2026, 12, 7, 23, 0):
            self.assertEqual(sync_daily_verses.apply(kwargs={'nightly': True}).get()['synced'],
                             '2026-12-08 Filipeni 1:21')


class FetchDailyVersesCommandTests(TestCase):
    def run_command(self):
        out = StringIO()
        call_command('fetch_daily_verses', stdout=out)
        return out.getvalue()

    def test_stores_the_feeds_verse(self):
        with feed_answers(DEC_8), at(2026, 12, 8, 9, 0):
            output = self.run_command()
        self.assertIn('2026-12-08  Filipeni 1:21 (Cornilescu)  Căci, pentru mine', output)
        self.assertTrue(DailyVerse.objects.filter(date=date(2026, 12, 8)).exists())

    def test_says_when_the_feed_still_shows_yesterday(self):
        # 22:30 UTC on the 7th is 00:30 on the 8th in Romania.
        yesterday = DEC_8.replace(b'2026-12-08T08:00:00Z', b'2026-12-07T08:00:00Z')
        with feed_answers(yesterday), at(2026, 12, 7, 22, 30):
            output = self.run_command()
        self.assertIn('still shows the verse of 2026-12-07, not of today (2026-12-08)', output)

    def test_the_site_down_is_an_error(self):
        with feed_down(), self.assertRaises(CommandError):
            self.run_command()
