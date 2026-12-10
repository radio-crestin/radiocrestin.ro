from django.test import SimpleTestCase, override_settings

from superapp.apps.backups.settings import DEFAULT_RESTORE_SKIP_MODELS, extend_superapp_settings
from superapp.apps.backups.tasks.restore import restore_exclude_models

TYPES = {"all_models": {"models": "*", "exclude_models_from_import": ["contenttypes.contenttype", "auth.Permission"]}}


class RestoreExcludeModelsTests(SimpleTestCase):
    @override_settings(BACKUPS={"BACKUP_TYPES": TYPES, "RESTORE_SKIP_MODELS": ["auth.group", "auth.permission"]})
    def test_skipped_models_are_added_to_the_types_list_once(self):
        self.assertEqual(
            restore_exclude_models("all_models"), ["contenttypes.contenttype", "auth.Permission", "auth.group"]
        )

    @override_settings(BACKUPS={"BACKUP_TYPES": TYPES, "RESTORE_SKIP_MODELS": ["not_installed.model", "nonsense"]})
    def test_models_of_apps_that_are_not_installed_are_left_out(self):
        # loaddata --exclude raises CommandError on an unknown model.
        self.assertEqual(restore_exclude_models("all_models"), ["contenttypes.contenttype", "auth.Permission"])

    @override_settings(BACKUPS={"BACKUP_TYPES": TYPES, "RESTORE_SKIP_MODELS": ["auth.group"]})
    def test_unknown_type(self):
        self.assertEqual(restore_exclude_models("other"), ["auth.group"])

    def test_the_audit_trail_is_skipped_by_default(self):
        main_settings = {"INSTALLED_APPS": [], "BACKUPS": {"BACKUP_TYPES": TYPES}}
        extend_superapp_settings(main_settings)
        self.assertEqual(main_settings["BACKUPS"]["RESTORE_SKIP_MODELS"], DEFAULT_RESTORE_SKIP_MODELS)
        self.assertIn("admin_portal.auditevent", DEFAULT_RESTORE_SKIP_MODELS)
        self.assertIn("admin_portal.auditoutbox", DEFAULT_RESTORE_SKIP_MODELS)

    def test_the_project_can_replace_the_list(self):
        main_settings = {"INSTALLED_APPS": [], "BACKUPS": {"RESTORE_SKIP_MODELS": []}}
        extend_superapp_settings(main_settings)
        self.assertEqual(main_settings["BACKUPS"]["RESTORE_SKIP_MODELS"], [])
