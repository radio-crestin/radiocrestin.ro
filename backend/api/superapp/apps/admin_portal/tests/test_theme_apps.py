"""A theme in another mini app (themes/README.md "A theme in your own mini app"): SUPERAPP_THEME is its import path;
it builds on a built-in theme (its tokens on <html data-theme>, its templates), adds its own stylesheets and scripts
after ours and its own templates before the built-in theme's; the system checks say what is wrong with one."""

import dataclasses
import tempfile
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import checks
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from .. import settings as admin_portal_settings
from .. import themes
from ..package import here
from ..themes import loaders
from ..themes.checks import check_theme_settings

HERE = __name__  # this module: the themes below are found by their import paths, as a project's are
ACME = themes.Theme(
    name="acme",
    label="Acme",
    description="Acme's brand on the dashboard theme.",
    accent="#0B7A75",
    extends="dashboard",
    stylesheets=("acme/tokens.css",),
    scripts=("acme/theme.js",),
)
ON_NOTHING = dataclasses.replace(ACME, extends="material")
NOT_A_THEME = {"name": "acme"}


class ThemeInAMiniAppTests(SimpleTestCase):
    def setUp(self):
        themes.find.cache_clear()
        self.addCleanup(themes.find.cache_clear)

    @override_settings(SUPERAPP_THEME=f"{HERE}.ACME")
    def test_its_import_path_chooses_it(self):
        self.assertIs(themes.active(), ACME)
        self.assertEqual(themes.active().tokens, "dashboard")  # the compiled tokens it starts from
        self.assertEqual(themes.accent(), "#0B7A75")

    def test_the_built_in_themes_have_import_paths_too(self):
        for name, path in themes.PATHS.items():
            self.assertIs(themes.find(path)[0], themes.THEMES[name])

    def test_its_templates_come_before_the_built_in_themes(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "templates" / "admin_portal").mkdir(parents=True)
            (Path(folder) / "templates" / "admin_portal" / "login.html").write_text("acme sign-in", encoding="utf-8")
            acme = dataclasses.replace(ACME, folder=Path(folder))
            self.assertEqual(
                loaders.folders(acme)[:4],
                [Path(folder) / "template_overrides", Path(folder) / "templates", *loaders.folders(themes.THEMES["dashboard"])[:2]],
            )
            with mock.patch(f"{HERE}.ACME", acme), override_settings(SUPERAPP_THEME=f"{HERE}.ACME"):
                self.assertEqual(render_to_string("admin_portal/login.html"), "acme sign-in")

    def test_what_is_wrong_with_a_theme_is_said(self):
        for value, said in (
            ("superapp.apps.nowhere.THEME", "can't be imported"),
            (f"{HERE}.NOT_A_THEME", "is a dict, not a Theme"),
            (f"{HERE}.ON_NOTHING", "extends 'material', which is no built-in theme"),
            ("material", "no built-in theme is called 'material'"),
        ):
            with self.subTest(value), override_settings(SUPERAPP_THEME=value):
                (error,) = check_theme_settings()
                self.assertEqual((error.id, error.level), ("admin_portal.E201", checks.ERROR))
                self.assertIn(said, error.msg)
                self.assertIs(themes.active(), themes.THEMES["dashboard"])  # the page still draws

    @override_settings(SUPERAPP_THEME=f"{HERE}.ACME")
    def test_a_stylesheet_or_script_that_isnt_there_is_reported(self):
        self.assertEqual([warning.id for warning in check_theme_settings()], ["admin_portal.W202"] * 2)


class SettingsTests(SimpleTestCase):
    def _settings(self, **project):
        main_settings = {
            "TEMPLATES": [{"DIRS": []}],
            "INSTALLED_APPS": [],
            "MIDDLEWARE": ["django.middleware.security.SecurityMiddleware"],
            **project,
        }
        admin_portal_settings.extend_superapp_settings(main_settings)
        return main_settings

    def test_the_settings_name_the_theme_by_its_import_path(self):
        self.assertEqual(self._settings()["SUPERAPP_THEME"], here(".themes.dashboard.THEME"))

    def test_a_projects_own_choice_stays(self):
        self.assertEqual(self._settings(SUPERAPP_THEME=f"{HERE}.ACME")["SUPERAPP_THEME"], f"{HERE}.ACME")


class PageTests(TestCase):
    def setUp(self):
        themes.find.cache_clear()
        self.addCleanup(themes.find.cache_clear)
        user = get_user_model().objects.create_superuser("acme-admin", "acme-admin@example.com", "x")
        self.client.force_login(user)

    @override_settings(SUPERAPP_THEME=f"{HERE}.ACME")
    def test_the_page_loads_its_files_after_ours(self):
        body = self.client.get(reverse("admin:index")).content.decode()
        self.assertIn('data-theme="dashboard"', body)
        css, ours = body.index('href="/static/acme/tokens.css"'), body.index("admin_portal/theme/ui.css")
        script, bundle = body.index('src="/static/acme/theme.js" defer'), body.index("admin_portal/theme/ui.js")
        self.assertLess(ours, css)
        self.assertLess(bundle, script)
        self.assertLess(script, body.index("admin_portal/theme/vendor/alpine.min.js"))  # before Alpine starts
