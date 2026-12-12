"""Widgets and pages under the strict Content Security Policy: django-svelte-jsoneditor's JSON editor starts from a
static module instead of an inline one, and the theme's add page loads Django's JavaScript catalog for the date
and time shortcuts."""

import hashlib
import re
from pathlib import Path

import django_svelte_jsoneditor
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django_svelte_jsoneditor.widgets import SvelteJSONEditorWidget

from .. import settings as admin_portal_settings
from ..package import here

URLS = here(".tests.urls")
UPSTREAM = (
    Path(django_svelte_jsoneditor.__file__).resolve().parent
    / "templates"
    / "django_svelte_jsoneditor"
    / "widgets"
    / "svelte_jsoneditor.html"
)
# sha256 of django-svelte-jsoneditor 0.4.5's widget template, which themes/base/template_overrides/ copies without its
# inline script. When the package changes it, compare our copy with the new one, carry the change over and update this.
UPSTREAM_SHA256 = "ab3c07395935ed9a1a4bd4dcb91eec278a1b3ce3ef32d71a5b050e270875232d"


def _inline_scripts(html):
    return [tag for tag in re.findall(r"<script\b[^>]*>", html) if "src=" not in tag and "application/json" not in tag]


class JSONEditorTests(SimpleTestCase):
    def test_upstream_template_is_the_one_we_copied(self):
        self.assertEqual(hashlib.sha256(UPSTREAM.read_bytes()).hexdigest(), UPSTREAM_SHA256)

    def test_the_widget_carries_no_inline_script(self):
        widget = SvelteJSONEditorWidget(props={"mode": "tree"}, allow_file_import=True)
        html = widget.render("data", '{"a": "<b>"}', attrs={"id": "id_data"})
        self.assertEqual(_inline_scripts(html), [])
        self.assertIn('data-json-editor="id_data"', html)
        self.assertIn('data-json-editor-import="id_data"', html)
        self.assertIn("django_svelte_jsoneditor/js/svelte_jsoneditor.js", html)
        self.assertIn('src="/static/admin_portal/js/json_editor.js"', html)
        # The props reach the module as an escaped attribute, the value stays in the textarea.
        self.assertIn("data-json-editor-props=\"{&quot;", html)
        self.assertIn("&quot;mode&quot;: &quot;tree&quot;", html)
        self.assertIn('name="data"', html)

    def test_the_start_module_exists(self):
        module = Path(admin_portal_settings.__file__).resolve().parent / "static" / "admin_portal" / "js" / "json_editor.js"
        source = module.read_text()
        self.assertIn("[data-json-editor]", source)
        self.assertIn("MutationObserver", source)


@override_settings(ROOT_URLCONF=URLS, SECURE_CSP=admin_portal_settings.strict_csp(), SECURE_CSP_REPORT_ONLY={})
class AddPageCatalogTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        name = "csp-admin@example.com" if "email" in user_model.USERNAME_FIELD else "csp-admin"
        user = user_model.objects.create(**{user_model.USERNAME_FIELD: name, "is_active": True})
        user.is_staff = user.is_superuser = True
        user.save()
        self.client.force_login(user)

    def test_the_add_page_loads_the_javascript_catalog_before_the_form_media(self):
        body = self.client.get(reverse("theme_test:auth_group_add")).content.decode()
        catalog = body.find(reverse("theme_test:jsi18n"))
        self.assertGreater(catalog, 0)
        self.assertLess(catalog, body.find("admin/js/core.js") if "admin/js/core.js" in body else len(body))
