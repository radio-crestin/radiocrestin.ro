import re
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from superapp.apps.backups.models import Backup, Restore

APP_ROOT = Path(__file__).resolve().parent.parent


class MigrationsCompleteTests(TestCase):
    def test_the_projects_migrations_match_the_models(self):
        # The project generates this app's migrations (superapp.yml: migrations: project). Exits with status 1 when
        # the models need a migration the project hasn't created yet: run `make makemigrations` after an update.
        if "backups" in getattr(settings, "MIGRATION_MODULES", {}):
            self.skipTest("the test settings replace the app's migrations (MIGRATION_MODULES)")
        call_command("makemigrations", "backups", check=True, dry_run=True, stdout=StringIO())


class ProjectGeneratedMigrationsTests(SimpleTestCase):
    def test_the_app_declares_project_generated_migrations(self):
        marker = re.search(r"^migrations:\s*(\w+)", (APP_ROOT / "superapp.yml").read_text(), re.M)
        self.assertEqual(marker.group(1), "project")

    def test_type_choices_are_a_callable(self):
        # The generated migrations refer to backup_type_choices instead of copying the project's BACKUP_TYPES, so
        # changing the backup types needs no migration.
        for model in (Backup, Restore):
            choices = model._meta.get_field("type").deconstruct()[3]["choices"]
            self.assertTrue(callable(choices), model)
