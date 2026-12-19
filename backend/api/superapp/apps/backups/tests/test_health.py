from datetime import timedelta
from unittest import mock

from celery.schedules import crontab
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from superapp.apps.backups import health
from superapp.apps.backups.models import Backup
from superapp.apps.backups.storage import PrivateBackupStorage

DEMO_STORAGE = {
    "S3_BACKUPS": {
        "access_key": "demo-access-key",
        "secret_key": "demo-secret-key",
        "bucket_name": "demo-backups",
        "endpoint_url": "https://s3.example.com",
        "region_name": "us-east-1",
    }
}
EVERY_3_HOURS = {
    "backups-scheduled-all_models-backup": {
        "task": "backups.automated_backup",
        "schedule": crontab(minute=0, hour="*/3"),
        "kwargs": {"backup_type": "all_models"},
    },
    "something-else": {"task": "other.task", "schedule": crontab()},
}


class HealthTestCase(SimpleTestCase):
    def setUp(self):
        if health.check is None:
            self.skipTest("the health app (superapp.apps.health) isn't installed")


class RegistrationTests(HealthTestCase):
    def test_registered_not_critical(self):
        from superapp.apps.health.registry import named

        self.assertFalse(named("backup-storage").critical)
        self.assertFalse(named("last-backup").critical)


class StorageCheckTests(HealthTestCase):
    @override_settings(S3_BACKUPS={}, AWS_STORAGE_BUCKET_NAME=None, CELERY_BEAT_SCHEDULE={})
    def test_not_configured_and_nothing_scheduled_is_skipped(self):
        self.assertEqual(health.storage_finding(PrivateBackupStorage()).status, "skipped")

    @override_settings(S3_BACKUPS={}, AWS_STORAGE_BUCKET_NAME=None, CELERY_BEAT_SCHEDULE=EVERY_3_HOURS)
    def test_not_configured_but_scheduled_fails(self):
        self.assertEqual(health.storage_finding(PrivateBackupStorage()).status, "fail")

    @override_settings(**DEMO_STORAGE)
    def test_reads_only_and_gives_up_quickly(self):
        storage = PrivateBackupStorage()
        probe = health.probe_storage(storage)
        self.assertIsNot(probe, storage)
        self.assertIs(health.probe_storage(storage), probe)  # made once
        self.assertEqual((probe.client_config.connect_timeout, probe.client_config.read_timeout), (1.0, 1.0))
        self.assertEqual(probe.client_config.retries["max_attempts"], 1)
        with mock.patch.object(type(probe), "exists", return_value=False) as exists:
            self.assertEqual(health.storage_finding(storage).status, "ok")
        exists.assert_called_once_with(health.PROBE_NAME)

    @override_settings(**DEMO_STORAGE)
    def test_storage_down_says_nothing_about_where(self):
        storage = PrivateBackupStorage()
        error = OSError("Could not connect to https://s3.example.com/demo-backups")
        with (
            mock.patch.object(type(storage), "exists", side_effect=error),
            self.assertLogs(health.logger, "WARNING"),
        ):
            finding = health.storage_finding(storage)
        self.assertEqual(finding.status, "fail")
        self.assertNotIn("example.com", f"{finding.message} {finding.fix}")


@override_settings(CELERY_BEAT_SCHEDULE=EVERY_3_HOURS)
class LastBackupTests(TestCase):
    def setUp(self):
        if health.check is None:
            self.skipTest("the health app (superapp.apps.health) isn't installed")

    def _backup(self, hours_ago, done=True):
        finished = timezone.now() - timedelta(hours=hours_ago)
        Backup.objects.bulk_create([Backup(type="all_models", done=done, finished_at=finished)])  # no task queued

    def test_nothing_scheduled_is_skipped(self):
        with override_settings(CELERY_BEAT_SCHEDULE={}):
            self.assertEqual(health.last_backup_finding().status, "skipped")

    def test_no_backup_yet(self):
        finding = health.last_backup_finding()
        self.assertEqual(finding.status, "warn")
        self.assertIn("has finished yet", finding.message)

    def test_on_time(self):
        self._backup(hours_ago=0.5)
        self.assertEqual(health.last_backup_finding().status, "ok")

    def test_late_after_the_schedule_and_the_grace(self):
        self._backup(hours_ago=5, done=True)
        self._backup(hours_ago=1, done=False)  # started, never finished: doesn't count
        finding = health.last_backup_finding()
        self.assertEqual(finding.status, "warn")
        self.assertIn("finished 5\xa0hours ago", finding.message)
