import re
from pathlib import Path

from django.contrib.auth.models import Group
from django.test import TestCase, override_settings
from django.urls import reverse

from ..admin import SuperAppTabularInline
from .test_post_actions import _user

URLS = "superapp.apps.admin_portal.tests.urls"
STATIC_JS = Path(__file__).resolve().parents[1] / "static/admin_portal/js/tabular_inline_import_export.js"


@override_settings(ROOT_URLCONF=URLS)
class InlineCopyPasteTests(TestCase):
    """SuperAppTabularInline renders unfold's tabular inline unchanged, plus the CSV buttons when asked for, on the
    record's edit page (`?_edit=1`: the record page itself is read-only, and the buttons' script loads with a page)."""

    @classmethod
    def setUpTestData(cls):
        cls.group = Group.objects.create(name="Reviewers")
        cls.boss = _user("boss", is_staff=True, is_superuser=True)
        cls.boss.groups.add(cls.group)

    def setUp(self):
        self.client.force_login(self.boss)

    def _change_form(self, site):
        # The record page is read-only; its form (with the inline's) is the change view's `?_edit=1`.
        return self.client.get(reverse(f"{site}:auth_group_change", args=[self.group.pk]), {"_edit": "1"})

    def test_buttons_are_rendered_for_the_inline(self):
        response = self._change_form("inline_copy_paste_test")
        # The buttons name the inline they belong to by its formset prefix.
        prefix = re.search(r'data-inline-copy-paste="([^"]+)"', response.content.decode()).group(1)
        self.assertContains(response, f'id="{prefix}-group"')
        self.assertContains(response, "export-tabularinline")
        self.assertContains(response, "import-tabularinline")
        self.assertContains(response, "admin_portal/js/tabular_inline_import_export.js")
        # unfold's own tabular inline is still there, with the row of the existing membership
        self.assertContains(response, 'data-inline-type="tabular"')
        self.assertContains(response, 'class="form-row')

    def test_no_buttons_without_the_flags(self):
        # Without them the inline is the edit form's summary rows (ui/containers.py), no CSV buttons.
        response = self._change_form("plain_inline_test")
        self.assertContains(response, 'data-inline="')
        self.assertNotContains(response, "data-inline-copy-paste")
        self.assertNotContains(response, "export-tabularinline")

    def test_the_inline_uses_the_wrapper_template(self):
        self.assertEqual(SuperAppTabularInline.template, "admin_portal/edit_inline/tabular.html")

    def test_a_copy_paste_inline_opens_the_edit_form_as_a_page(self):
        # Its script doesn't run in a drawer swapped in by htmx: the drawer sends the browser to the page instead.
        url = reverse("inline_copy_paste_test:auth_group_change", args=[self.group.pk]) + "?_edit=1"
        response = self.client.get(url, headers={"HX-Request": "true", "X-UI-Container": "drawer"})
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response["HX-Redirect"], url)

    def test_the_script_loads_after_djangos_jquery(self):
        # It uses django.jQuery, which admin/js/jquery.init.js makes (and takes the global $ away).
        page = self._change_form("inline_copy_paste_test").content.decode()
        order = [page.index(f'src="/static/{name}"') for name in (
            "admin/js/vendor/jquery/jquery.js", "admin/js/jquery.init.js",
            "admin_portal/js/tabular_inline_import_export.js",
        )]  # fmt: skip
        self.assertEqual(order, sorted(order))
        self.assertIn("django.jQuery(function($)", (STATIC_JS).read_text())
