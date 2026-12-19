from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from superapp.apps.backups.admin.storage_notice import file_download_link
from superapp.apps.backups.models import Backup, Restore
from superapp.apps.backups.storage import (
    STORAGE_NOT_CONFIGURED_MESSAGE,
    PrivateBackupStorage,
    is_backup_storage_configured,
)
from superapp.apps.backups.tasks.backup import automated_backup

# No bucket anywhere: a fresh project without S3 settings.
NO_STORAGE = {"S3_BACKUPS": {}, "AWS_STORAGE_BUCKET_NAME": None}
# A bucket with demo credentials: URLs are signed locally, nothing is uploaded or downloaded.
DEMO_STORAGE = {
    "S3_BACKUPS": {
        "access_key": "demo-access-key",
        "secret_key": "demo-secret-key",
        "bucket_name": "demo-backups",
        "endpoint_url": "https://s3.example.com",
        "region_name": "us-east-1",
    }
}


def make_superuser():
    user_model = get_user_model()
    fields = {user_model.USERNAME_FIELD: "backups-admin@example.com"}
    if user_model.USERNAME_FIELD != "email" and any(f.name == "email" for f in user_model._meta.fields):
        fields["email"] = "backups-admin@example.com"
    return user_model.objects.create_superuser(password="demo-password-for-tests", **fields)


def existing_row(model, **values):
    """A row as the tasks leave it, created without signals so no real backup or restore is queued."""
    model.objects.bulk_create([model(**values)])
    return model.objects.get(name=values["name"])


class DemoFile:
    """The parts of a FieldFile the link reads."""

    def __init__(self, name, storage):
        self.name = name
        self.storage = storage

    def __bool__(self):
        return True

    @property
    def url(self):
        return self.storage.url(self.name)


class StorageConfiguredTests(SimpleTestCase):
    @override_settings(**NO_STORAGE)
    def test_not_configured_without_a_bucket(self):
        self.assertFalse(is_backup_storage_configured(PrivateBackupStorage()))

    @override_settings(**DEMO_STORAGE)
    def test_configured_with_a_bucket(self):
        self.assertTrue(is_backup_storage_configured(PrivateBackupStorage()))

    @override_settings(**NO_STORAGE)
    def test_link_without_storage_is_the_plain_name(self):
        file = DemoFile("backups/backup_all_models_20261201_030000.zip", PrivateBackupStorage())
        with mock.patch.object(DemoFile, "url", new_callable=mock.PropertyMock) as url:
            self.assertEqual(file_download_link(file), file.name)
        url.assert_not_called()
        self.assertEqual(file_download_link(None), "-")

    @override_settings(**DEMO_STORAGE)
    def test_link_with_storage_is_signed(self):
        file = DemoFile("backups/backup_all_models_20261201_030000.zip", PrivateBackupStorage())
        link = str(file_download_link(file))
        self.assertIn(
            '<a href="https://s3.example.com/demo-backups/backups/backup_all_models_20261201_030000.zip?', link
        )
        self.assertIn("Signature=", link)


class AdminWithoutStorageTests(TestCase):
    def setUp(self):
        # The storage instances the models were built with, as a project without S3 settings has them.
        for model in (Backup, Restore):
            patcher = mock.patch.object(model._meta.get_field("file").storage, "bucket_name", None)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client.force_login(make_superuser())
        self.backup = existing_row(
            Backup, name="Old backup", file="backups/backup_all_models_20261201_030000.zip", done=True
        )
        self.restore = existing_row(Restore, name="Old restore", file=self.backup.file.name, done=True)

    def assert_notice(self, response):
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, str(STORAGE_NOT_CONFIGURED_MESSAGE).split(":")[0])
        self.assertContains(response, "backup_all_models_20261201_030000.zip")
        # No signed download URL anywhere on the page.
        self.assertNotContains(response, ".zip?")
        self.assertNotContains(response, "X-Amz-")

    def test_backup_list_and_detail_open(self):
        self.assert_notice(self.client.get(reverse("admin:backups_backup_changelist")))
        self.assert_notice(self.client.get(reverse("admin:backups_backup_change", args=[self.backup.pk])))

    def test_restore_list_and_detail_open(self):
        self.assert_notice(self.client.get(reverse("admin:backups_restore_changelist")))
        self.assert_notice(self.client.get(reverse("admin:backups_restore_change", args=[self.restore.pk])))

    def test_add_forms_open_and_refuse_to_save(self):
        for model, data in (
            (Backup, {"name": "New backup", "type": "all_models"}),
            (Restore, {"name": "New restore", "backup": self.backup.pk, "type": "all_models"}),
        ):
            with self.subTest(model=model.__name__):
                url = reverse(f"admin:backups_{model._meta.model_name}_add")
                self.assertEqual(self.client.get(url).status_code, 200)
                with mock.patch("superapp.apps.backups.signals.backup.process_backup.apply_async") as queued:
                    response = self.client.post(url, data)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, str(STORAGE_NOT_CONFIGURED_MESSAGE).split(":")[0])
                self.assertFalse(model.objects.filter(name=data["name"]).exists())
                queued.assert_not_called()

    def test_actions_report_the_missing_storage(self):
        with (
            mock.patch("superapp.apps.backups.services.sync_from_s3.sync_backups_from_s3") as sync,
            mock.patch("superapp.apps.backups.admin.backup.process_backup") as process_backup,
            mock.patch("superapp.apps.backups.admin.restore.process_restore") as process_restore,
        ):
            responses = [
                # POST: works whether or not the admin portal only runs actions on POST.
                self.client.post(reverse("admin:backups_backup_sync_from_s3_action")),
                self.client.post(reverse("admin:backups_backup_retry_backup", args=[self.backup.pk])),
                self.client.post(reverse("admin:backups_restore_retry_restore", args=[self.restore.pk])),
            ]
        sync.assert_not_called()
        process_backup.apply.assert_not_called()
        process_restore.apply.assert_not_called()
        for response in responses:
            self.assertEqual(response.status_code, 302)
            texts = [str(message) for message in get_messages(response.wsgi_request)]
            self.assertIn(str(STORAGE_NOT_CONFIGURED_MESSAGE), texts)

    def test_scheduled_backup_is_skipped(self):
        self.assertIsNone(automated_backup("all_models"))
        self.assertFalse(Backup.objects.exclude(pk=self.backup.pk).exists())
