import tempfile
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase, override_settings

from .. import health

HEALTH_APP = health.check is not None


class StorageCheckTests(SimpleTestCase):
    def setUp(self):
        if not HEALTH_APP:
            self.skipTest("the health app (superapp.apps.health) isn't installed")

    def test_registered_with_the_health_app(self):
        from superapp.apps.health.registry import named

        found = named("storage")
        self.assertIsNotNone(found)
        self.assertFalse(found.critical)

    def test_only_reads(self):
        backend = mock.Mock()
        backend.exists.return_value = False  # not found, but the storage answered
        finding = health.storage_finding(backend)
        self.assertEqual(finding.status, "ok")
        backend.exists.assert_called_once_with("health-probes/read-probe.txt")
        backend.save.assert_not_called()
        backend.delete.assert_not_called()
        backend.open.assert_not_called()

    def test_leaves_the_filesystem_untouched(self):
        with tempfile.TemporaryDirectory() as root:
            default = {"BACKEND": "django.core.files.storage.FileSystemStorage", "OPTIONS": {"location": root}}
            with override_settings(STORAGES={**settings.STORAGES, "default": default}):
                self.assertEqual(health.storage().status, "ok")
            self.assertEqual(list(Path(root).rglob("*")), [])

    def test_fails_without_saying_why_when_the_storage_does_not_answer(self):
        backend = mock.Mock()
        backend.exists.side_effect = OSError("403 Forbidden for s3.internal")
        with self.assertLogs(health.logger, "WARNING"):
            finding = health.storage_finding(backend)
        self.assertEqual(finding.status, "fail")
        self.assertNotIn("403", f"{finding.message} {finding.fix}")  # the error text goes to the log only

    @override_settings(SUPERAPP_HEALTH_STORAGE_PROBE_KEY="health/probe.txt")
    def test_probe_key_must_exist(self):
        backend = mock.Mock()
        backend.exists.return_value = True
        self.assertEqual(health.storage_finding(backend).status, "ok")
        backend.exists.return_value = False
        self.assertEqual(health.storage_finding(backend).status, "warn")
        backend.exists.assert_called_with("health/probe.txt")
