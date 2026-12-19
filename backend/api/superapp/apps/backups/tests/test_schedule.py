import asyncio
from unittest import skipUnless

from django.apps import apps
from django.conf import settings
from django.test import SimpleTestCase, TestCase, override_settings

from superapp.apps.backups.schedule import manage_periodic_tasks

CELERY_BEAT_INSTALLED = apps.is_installed("django_celery_beat")


class StartupTests(SimpleTestCase):
    def test_ready_does_not_query_the_database_inside_an_event_loop(self):
        # Under an ASGI server ready() runs inside the event loop. It used to query the PeriodicTask table there and
        # log "Error managing PeriodicTask records: You cannot call this from an async context" at every start.
        app_config = apps.get_app_config("backups")

        async def start():
            app_config.ready()

        with self.assertNoLogs("superapp.apps.backups.schedule", level="WARNING"):
            asyncio.run(start())


@skipUnless(CELERY_BEAT_INSTALLED, "django_celery_beat is not installed")
class PeriodicTaskSyncTests(TestCase):
    def setUp(self):
        from django_celery_beat.models import IntervalSchedule, PeriodicTask

        self.PeriodicTask = PeriodicTask
        every_day = IntervalSchedule.objects.create(every=1, period=IntervalSchedule.DAYS)
        for name, enabled in (("nightly", True), ("removed", True), ("weekly", False)):
            PeriodicTask.objects.create(
                name=f"backups-scheduled-{name}-backup",
                task="backups.automated_backup",
                interval=every_day,
                enabled=enabled,
            )

    def backups_setting(self):
        types = {
            "nightly": {"name": "Nightly", "models": "*", "schedule": {"enabled": True, "hour": 2}},
            "weekly": {"name": "Weekly", "models": "*", "schedule": {"enabled": True, "day_of_week": 0}},
        }
        return override_settings(BACKUPS={**settings.BACKUPS, "BACKUP_TYPES": types})

    def enabled(self):
        return dict(self.PeriodicTask.objects.filter(name__startswith="backups-").values_list("name", "enabled"))

    def assert_synced(self):
        self.assertEqual(
            self.enabled(),
            {
                "backups-scheduled-nightly-backup": True,
                "backups-scheduled-removed-backup": False,
                "backups-scheduled-weekly-backup": True,
            },
        )

    def test_manage_periodic_tasks(self):
        with self.backups_setting():
            manage_periodic_tasks()
        self.assert_synced()

    def test_runs_when_beat_starts(self):
        from celery.signals import beat_init

        with self.backups_setting():
            beat_init.send(sender=None)
        self.assert_synced()

    def test_runs_after_migrate(self):
        from django.core.management.sql import emit_post_migrate_signal

        with self.backups_setting():
            emit_post_migrate_signal(verbosity=0, interactive=False, db="default")
        self.assert_synced()
