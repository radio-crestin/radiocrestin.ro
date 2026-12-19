"""The project's time zone is Romania's, and Celery beat doesn't follow it: every scheduled task keeps its UTC time
(CELERY_TIMEZONE and the Celery app's timezone are UTC), so moving TIME_ZONE from Berlin to Bucharest shifted none."""
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

from celery.schedules import crontab
from django.conf import settings
from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from django_celery_beat.models import CrontabSchedule

from superapp.apps.tasks.celery_entrypoint import celery_app


class TimeZoneTests(SimpleTestCase):
    def test_the_admin_is_on_romanian_time(self):
        self.assertEqual(settings.TIME_ZONE, 'Europe/Bucharest')
        late_evening_utc = datetime(2026, 12, 10, 23, 30, tzinfo=dt_timezone.utc)
        self.assertEqual(timezone.localdate(late_evening_utc).isoformat(), '2026-12-11')  # past midnight in Romania

    def test_celery_runs_on_utc(self):
        self.assertEqual(settings.CELERY_TIMEZONE, 'UTC')
        self.assertEqual(str(celery_app.timezone), 'UTC')


def stored(schedule):
    """A crontab as django_celery_beat's DatabaseScheduler keeps it (beat runs on our Celery app)."""
    return CrontabSchedule.from_schedule(crontab(
        minute=schedule._orig_minute, hour=schedule._orig_hour, day_of_week=schedule._orig_day_of_week,
        day_of_month=schedule._orig_day_of_month, month_of_year=schedule._orig_month_of_year, app=celery_app))


class BeatScheduleTests(TestCase):
    """The schedules in settings (radio_crestin, radio_crestin_scraping, partners, backups: 02:00, 02:15, 02:30,
    03:00 on Mondays, 09:00) are crontabs read on UTC. Locally SETUP_SCHEDULED_TASKS may leave most of them out:
    the rule is checked on crontabs like theirs, and on every one this environment has."""

    def test_a_crontab_is_kept_and_run_on_utc(self):
        for hour, minute in ((2, 0), (2, 15), (3, 0), (9, 0)):
            with self.subTest(at=f'{hour:02}:{minute:02}'):
                kept = stored(crontab(hour=hour, minute=minute))
                self.assertEqual(str(kept.timezone), 'UTC')
                schedule = kept.schedule
                last_run = datetime(2026, 12, 10, hour, minute, 5, tzinfo=dt_timezone.utc)
                at = datetime(2026, 12, 11, hour, minute, tzinfo=dt_timezone.utc)
                schedule.nowfun = lambda: at - timedelta(minutes=1)  # a minute before, UTC: not yet
                self.assertFalse(schedule.is_due(last_run).is_due)
                schedule.nowfun = lambda: at + timedelta(seconds=30)  # (in Romania it is 2 or 3 hours later)
                self.assertTrue(schedule.is_due(last_run).is_due)

    def test_every_crontab_in_settings_is_on_utc(self):
        for name, entry in settings.CELERY_BEAT_SCHEDULE.items():
            if isinstance(entry['schedule'], crontab):
                with self.subTest(task=name):
                    self.assertEqual(str(stored(entry['schedule']).timezone), 'UTC')
