"""The themes' folders (themes/README.md "Folders"): a template is looked for in the project's own folders, then the
active theme's, then themes/base/, then the apps'; the settings put the themes' loader there."""

import dataclasses
import tempfile
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.template.loader import get_template, render_to_string
from django.test import SimpleTestCase, override_settings

from .. import settings as admin_portal_settings
from .. import themes
from ..package import here
from ..themes import loaders
from ..themes.checks import check_theme_loader

CACHED = "django.template.loaders.cached.Loader"
FILESYSTEM = "django.template.loaders.filesystem.Loader"
APP_DIRECTORIES = "django.template.loaders.app_directories.Loader"
THEME = here(".themes.loaders.Loader")


def _write(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")


def _project_templates(folder: Path) -> list[dict]:
    """The example project's TEMPLATES with a project folder of its own first in DIRS."""
    engine = settings.TEMPLATES[0]
    return [{**engine, "DIRS": [folder, *engine["DIRS"]]}]


class LookupOrderTests(SimpleTestCase):
    def test_the_active_theme_then_base(self):
        root = loaders.ROOT
        self.assertEqual(
            loaders.folders(themes.THEMES["unfold"]),
            [
                root / "unfold" / "template_overrides",
                root / "unfold" / "templates",
                root / "base" / "template_overrides",
                root / "base" / "templates",
            ],
        )

    def test_the_shared_files_live_in_base(self):
        self.assertTrue(get_template("admin_portal/login.html").origin.name.startswith(str(loaders.ROOT / "base")))
        self.assertTrue(get_template("admin/base.html").origin.name.startswith(str(loaders.ROOT / "base")))

    def test_after_our_templates_come_the_apps(self):
        self.assertIn("/unfold/templates/", get_template("unfold/layouts/base.html").origin.name)


class ProjectWinsTests(SimpleTestCase):
    """A project's copy of one of our templates, or of a template we override, is the one drawn, in every theme."""

    def test_a_projects_copy_wins_over_base(self):
        with tempfile.TemporaryDirectory() as folder:
            _write(Path(folder), {"admin_portal/login.html": "project sign-in", "unfold/helpers/header.html": "head"})
            with override_settings(TEMPLATES=_project_templates(Path(folder))):
                self.assertEqual(render_to_string("admin_portal/login.html"), "project sign-in")
                self.assertTrue(get_template("unfold/helpers/header.html").origin.name.startswith(folder))

    def test_a_projects_copy_wins_over_the_active_themes(self):
        with tempfile.TemporaryDirectory() as theme_root, tempfile.TemporaryDirectory() as project:
            _write(Path(theme_root), {"unfold/templates/admin_portal/login.html": "theme", "base/templates/x.html": ""})
            _write(Path(project), {"admin_portal/login.html": "project"})
            with (
                mock.patch.object(loaders, "ROOT", Path(theme_root)),
                override_settings(TEMPLATES=_project_templates(Path(project)), SUPERAPP_THEME="unfold"),
            ):
                self.assertEqual(render_to_string("admin_portal/login.html"), "project")


class ThemeReplacesBaseTests(SimpleTestCase):
    """A theme replaces a base file by holding one at the same relative path; {% extends %} of the same name reaches
    base's."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        _write(
            Path(folder.name),
            {
                "base/templates/ui/page.html": "{% block body %}base{% endblock %}",
                "unfold/templates/ui/page.html": '{% extends "ui/page.html" %}{% block body %}unfold+{{ block.super }}'
                "{% endblock %}",
                "unfold/template_overrides/unfold/helpers/header.html": "unfold's header",
            },
        )
        unfold = dataclasses.replace(themes.THEMES["unfold"], folder=Path(folder.name) / "unfold")
        for patcher in (
            mock.patch.object(loaders, "ROOT", Path(folder.name)),
            mock.patch.dict(themes.THEMES, {"unfold": unfold}),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        themes.find.cache_clear()
        self.addCleanup(themes.find.cache_clear)

    def test_the_active_themes_file_wins(self):
        with override_settings(SUPERAPP_THEME="unfold"):
            self.assertEqual(render_to_string("ui/page.html"), "unfold+base")
            self.assertEqual(render_to_string("unfold/helpers/header.html"), "unfold's header")

    def test_another_theme_draws_base(self):
        with override_settings(SUPERAPP_THEME="dashboard"):
            self.assertEqual(render_to_string("ui/page.html"), "base")
            self.assertIn("/unfold/templates/", get_template("unfold/helpers/header.html").origin.name)


class SettingsTests(SimpleTestCase):
    """settings._theme puts the themes' loader after the project's folders and before the apps'."""

    def _templates(self, **template):
        main_settings = {
            "BASE_DIR": Path("/app"),
            "TEMPLATES": [{"DIRS": [Path("/app/superapp/templates")], **template}],
            "INSTALLED_APPS": [],
            "MIDDLEWARE": [
                "django.middleware.security.SecurityMiddleware",
                "django.contrib.messages.middleware.MessageMiddleware",
            ],
        }
        admin_portal_settings.extend_superapp_settings(main_settings)
        return main_settings["TEMPLATES"][0]

    def test_djangos_default_loaders_written_out(self):
        template = self._templates(APP_DIRS=True)
        self.assertEqual(template["OPTIONS"]["loaders"], [(CACHED, [FILESYSTEM, THEME, APP_DIRECTORIES])])
        self.assertNotIn("APP_DIRS", template)  # Django refuses APP_DIRS beside loaders
        self.assertEqual(template["DIRS"], [Path("/app/superapp/templates")])  # the project's own, unchanged

    def test_without_app_directories(self):
        self.assertEqual(self._templates()["OPTIONS"]["loaders"], [(CACHED, [FILESYSTEM, THEME])])

    def test_a_projects_own_loaders(self):
        template = self._templates(OPTIONS={"loaders": [FILESYSTEM, APP_DIRECTORIES]})
        self.assertEqual(template["OPTIONS"]["loaders"], [FILESYSTEM, THEME, APP_DIRECTORIES])
        template = self._templates(OPTIONS={"loaders": [(CACHED, (FILESYSTEM, APP_DIRECTORIES))]})
        self.assertEqual(template["OPTIONS"]["loaders"], [(CACHED, [FILESYSTEM, THEME, APP_DIRECTORIES])])
        template = self._templates(OPTIONS={"loaders": [(CACHED, [FILESYSTEM, THEME, APP_DIRECTORIES])]})
        self.assertEqual(template["OPTIONS"]["loaders"], [(CACHED, [FILESYSTEM, THEME, APP_DIRECTORIES])])


class LoaderCheckTests(SimpleTestCase):
    def test_the_projects_settings_have_it(self):
        self.assertEqual(check_theme_loader(), [])

    @override_settings(TEMPLATES=[{"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True}])
    def test_templates_set_after_the_settings_ran(self):
        self.assertEqual([error.id for error in check_theme_loader()], ["admin_portal.E203"])
