"""The morning sync of the verses of the day from versete-biblice.ro."""
from datetime import date
from unittest import mock

from django.conf import settings
from django.test import TestCase

from ..models import DailyVerse
from ..services import daily_verse_sync
from ..services.daily_verse import verse_for


def verse(book_slug, book_name, chapter, number, text):
    return {'bookSlug': book_slug, 'bookName': book_name, 'chapter': chapter, 'verse': number, 'text': text}


JOHN_3_16_17 = {
    'date': '2026-12-07',
    'reference': 'John 3:16-17',
    'verses': [
        verse('john', 'Ioan', 3, 16, 'Fiindcă atât de mult a iubit Dumnezeu lumea...'),
        verse('john', 'Ioan', 3, 17, 'Dumnezeu, în adevăr, n-a trimis pe Fiul Său în lume...'),
    ],
}


def site_answers(*entries):
    response = mock.Mock()
    response.json.return_value = {'success': True, 'count': len(entries), 'dailyVerses': list(entries)}
    return mock.patch.object(daily_verse_sync.requests, 'get', return_value=response)


class DailyVerseSyncTests(TestCase):
    def test_a_day_gets_the_sites_verse_in_romanian(self):
        with site_answers(JOHN_3_16_17) as get:
            daily_verse_sync.sync(date(2026, 12, 6))

        params = get.call_args.kwargs['params']
        self.assertEqual((params['startDate'], params['endDate']), ('2026-12-06', '2026-12-13'))
        pinned = verse_for(date(2026, 12, 7))
        self.assertEqual(pinned.reference, 'Ioan 3:16-17')
        self.assertTrue(pinned.text.startswith('Fiindcă atât de mult'))
        self.assertIn('Dumnezeu, în adevăr', pinned.text)
        self.assertEqual(pinned.translation, 'VDCC')

    def test_a_verse_across_chapters_keeps_the_sites_reference(self):
        entry = {**JOHN_3_16_17, 'verses': [
            verse('john', 'Ioan', 3, 36, 'a'), verse('john', 'Ioan', 4, 1, 'b'),
        ]}
        self.assertEqual(daily_verse_sync.romanian_reference(entry), 'John 3:16-17')

    def test_a_rerun_updates_the_day_and_keeps_its_picture_and_choice(self):
        with site_answers(JOHN_3_16_17):
            daily_verse_sync.sync(date(2026, 12, 6))
        DailyVerse.objects.filter(date=date(2026, 12, 7)).update(
            image_url='https://cdn.example.com/ioan.jpg', enabled=False)
        changed = {**JOHN_3_16_17, 'verses': [verse('psalms', 'Psalmii', 23, 1, 'Domnul este Păstorul meu')]}
        with site_answers(changed):
            daily_verse_sync.sync(date(2026, 12, 6))

        day = DailyVerse.objects.get(date=date(2026, 12, 7))
        self.assertEqual(day.reference, 'Psalmii 23:1')
        self.assertEqual((day.image_url, day.enabled), ('https://cdn.example.com/ioan.jpg', False))

    def test_a_day_may_repeat_one_of_our_own_verses(self):
        DailyVerse.objects.create(reference='Ioan 3:16-17', text='Our text')
        with site_answers(JOHN_3_16_17):
            daily_verse_sync.sync(date(2026, 12, 6))
        self.assertEqual(DailyVerse.objects.filter(reference='Ioan 3:16-17').count(), 2)

    def test_days_the_site_has_no_verse_for_keep_our_own(self):
        own = DailyVerse.objects.create(reference='Psalmii 23:1', text='Domnul este Păstorul meu')
        with site_answers():
            self.assertEqual(daily_verse_sync.sync(date(2026, 12, 6)), [])
        self.assertEqual(verse_for(date(2026, 12, 7)), own)

    def test_it_runs_at_seven_in_the_morning_romanian_time(self):
        schedule = settings.CELERY_BEAT_SCHEDULE['sync-daily-verses']['schedule']
        self.assertEqual((schedule._orig_hour, schedule._orig_minute), (7, 0))
        self.assertEqual(str(schedule.tz), 'Europe/Bucharest')
