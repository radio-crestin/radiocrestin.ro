from pathlib import Path

from django.test import SimpleTestCase

from .. import settings as admin_portal_settings
from ..ui import tokens


def _main_settings(**extra):
    return {
        "BASE_DIR": Path("/app"),
        "TEMPLATES": [{"DIRS": []}],
        "INSTALLED_APPS": ["superapp.apps.accounts"],
        "MIDDLEWARE": ["django.middleware.security.SecurityMiddleware"],
        # The Settings page's sidebar item has its own tests (test_settings_groups.py).
        "SUPERAPP_SETTINGS_SIDEBAR_GROUP": None,
        **extra,
    }


def accounts_settings(main_settings):
    """An app sorting before admin_portal ("accounts"), using the documented pattern."""
    unfold = main_settings.setdefault("UNFOLD", {})
    unfold.setdefault("SIDEBAR", {}).setdefault("navigation", []).append(
        {"title": "Accounts", "items": [{"title": "Users", "link": "/portal/accounts/user/"}]}
    )
    unfold.setdefault("TABS", []).append({"models": ["accounts.user"], "items": []})


def tasks_settings(main_settings):
    """An app sorting after admin_portal ("tasks"), same pattern."""
    main_settings.setdefault("UNFOLD", {}).setdefault("SIDEBAR", {}).setdefault("navigation", []).append(
        {"title": "Tasks", "items": []}
    )


class UnfoldSettingsOrderTests(SimpleTestCase):
    """admin_portal merges its UNFOLD defaults into what earlier apps set instead of replacing it."""

    def test_app_before_admin_portal_keeps_its_entries(self):
        main_settings = _main_settings()
        accounts_settings(main_settings)
        admin_portal_settings.extend_superapp_settings(main_settings)
        tasks_settings(main_settings)

        unfold = main_settings["UNFOLD"]
        self.assertEqual([group["title"] for group in unfold["SIDEBAR"]["navigation"]], ["Accounts", "Tasks"])
        # the app's tab is kept after admin_portal's own (the audit trail's)
        self.assertEqual([tab["models"] for tab in unfold["TABS"]], [["admin_portal.auditevent"], ["accounts.user"]])
        # admin_portal's own defaults are still there
        self.assertTrue(unfold["SIDEBAR"]["show_all_applications"])
        self.assertEqual(unfold["SITE_SYMBOL"], "settings")
        # the admin theme draws the page with its own stylesheet (skeleton.html), so none is added by default
        self.assertEqual(unfold["STYLES"], [])

    def test_values_set_earlier_win_and_lists_are_extended(self):
        extra_script = "my_app/js/extra.js"
        main_settings = _main_settings(
            SUPERAPP_SITE_NAME="Demo",
            UNFOLD={"SITE_SYMBOL": "rocket", "SCRIPTS": [extra_script], "COLORS": {"base": {"50": "#fff"}}},
        )
        admin_portal_settings.extend_superapp_settings(main_settings)

        unfold = main_settings["UNFOLD"]
        self.assertEqual(unfold["SITE_SYMBOL"], "rocket")
        self.assertEqual(unfold["SITE_HEADER"], "Demo")
        self.assertEqual(unfold["SCRIPTS"][-1], extra_script)
        self.assertEqual(len(unfold["SCRIPTS"]), 2)
        # the project's colours win key by key over the theme's (ui/tokens.py)
        self.assertEqual(unfold["COLORS"]["base"]["50"], "#fff")
        self.assertEqual(unfold["COLORS"]["base"]["200"], tokens.BASE["200"])
        self.assertEqual(unfold["COLORS"]["primary"]["600"], tokens.PRIMARY["600"])

    def test_without_earlier_settings(self):
        main_settings = _main_settings()
        admin_portal_settings.extend_superapp_settings(main_settings)
        self.assertEqual(main_settings["UNFOLD"]["SIDEBAR"]["navigation"], [])
        self.assertEqual(main_settings["UNFOLD"]["SITE_HEADER"], "SuperApp")
