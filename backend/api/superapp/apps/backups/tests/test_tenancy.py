from types import SimpleNamespace
from unittest import mock, skipIf

from django.conf import settings
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase

from superapp.apps.backups import tenancy
from superapp.apps.backups.models import Backup, Restore


def project_settings(**values):
    return SimpleNamespace(**{"INSTALLED_APPS": ["django.contrib.auth", "superapp.apps.backups"], **values})


class MultiTenantDetectionTests(SimpleTestCase):
    def detect(self, django_multitenant_installed=True, **values):
        spec = object() if django_multitenant_installed else None
        with (
            mock.patch.object(tenancy, "settings", project_settings(**values)),
            mock.patch.object(tenancy.importlib.util, "find_spec", return_value=spec),
        ):
            return tenancy.is_multi_tenant_configured()

    def test_off_without_the_multi_tenant_app(self):
        self.assertFalse(self.detect(TENANT_MODEL="organizations.Organization"))

    def test_off_when_the_app_is_installed_but_tenant_model_is_not_set(self):
        # Used to crash every startup with "ValueError: TENANT_MODEL is not set in settings".
        apps = ["superapp.apps.multi_tenant", "superapp.apps.backups"]
        self.assertFalse(self.detect(INSTALLED_APPS=apps))
        self.assertFalse(self.detect(INSTALLED_APPS=apps, TENANT_MODEL=""))

    def test_off_without_django_multitenant(self):
        apps = ["superapp.apps.multi_tenant", "superapp.apps.backups"]
        self.assertFalse(
            self.detect(
                INSTALLED_APPS=apps, TENANT_MODEL="organizations.Organization", django_multitenant_installed=False
            )
        )

    def test_on_when_configured(self):
        for app in ("superapp.apps.multi_tenant", "superapp.apps.multi_tenant.apps.MultiTenantConfig"):
            with self.subTest(app=app):
                self.assertTrue(self.detect(INSTALLED_APPS=[app], TENANT_MODEL="organizations.Organization"))


@skipIf(tenancy.MULTI_TENANT_ENABLED, "this project uses multi-tenancy")
class WithoutMultiTenancyTests(SimpleTestCase):
    def test_models_have_no_tenant_field(self):
        for model in (Backup, Restore):
            with self.subTest(model=model.__name__):
                self.assertNotIn("tenant", [field.name for field in model._meta.get_fields()])

    def test_helpers_do_nothing(self):
        self.assertIsNone(tenancy.get_tenant_model())
        tenancy.set_current_tenant(object())
        tenancy.unset_current_tenant()

    def test_create_backup_refuses_a_tenant_id(self):
        backup_type = next(iter(settings.BACKUPS["BACKUP_TYPES"]))
        with self.assertRaisesMessage(CommandError, "--tenant-id needs the multi_tenant app"):
            call_command("create_backup", "--file", "/tmp/unused.zip", "--backup-type", backup_type, "--tenant-id", "1")
