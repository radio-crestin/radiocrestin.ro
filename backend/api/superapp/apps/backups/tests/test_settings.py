from django.test import SimpleTestCase

from superapp.apps.backups.settings import extend_superapp_settings


class ExtendSettingsTests(SimpleTestCase):
    def test_works_before_or_without_admin_portal(self):
        # Without UNFOLD (admin-portal not loaded yet, or not installed) this raised KeyError: 'UNFOLD'.
        main_settings = {"INSTALLED_APPS": ["django.contrib.admin"]}
        extend_superapp_settings(main_settings)
        navigation = main_settings["UNFOLD"]["SIDEBAR"]["navigation"]
        self.assertEqual([section["icon"] for section in navigation], ["database"])
        self.assertEqual(main_settings["INSTALLED_APPS"][0], "superapp.apps.backups")

    def test_keeps_existing_navigation(self):
        main_settings = {"INSTALLED_APPS": [], "UNFOLD": {"SIDEBAR": {"navigation": [{"title": "Project"}]}}}
        extend_superapp_settings(main_settings)
        navigation = main_settings["UNFOLD"]["SIDEBAR"]["navigation"]
        self.assertEqual(navigation[0], {"title": "Project"})
        self.assertEqual(len(navigation), 2)
