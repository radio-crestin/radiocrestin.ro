import json
import re
import shutil
import subprocess
from pathlib import Path
from unittest import skipUnless

from django.contrib.auth.models import Group
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from ..admin import SuperAppTabularInline
from ..package import here
from ..ui.exchange_formats import neutralise
from .test_post_actions import _user

URLS = here(".tests.urls")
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


FORMULAS = ["=SUM(A2:A3)*10", "+1+1", "-A1", "@SUM(1+1)", "\t=1", "\r=1", "=", "-"]
PLAIN = ["", "plain", "-5", "+3.25", "-1,5", "1e5", ".5", "a=b", " =1"]


@skipUnless(shutil.which("node"), "needs Node to run the inline's script")
class CopiedCellsTests(SimpleTestCase):
    """Copy as CSV hands a spreadsheet no formula (the rule of every export, ui/exchange_formats.py neutralise), keeps
    a tab inside a value in its own cell, and paste takes back the ' that copy added."""

    def _js(self, function, values):
        script = (
            "globalThis.django = {jQuery() {}};\n"  # the buttons' handlers: not needed here
            + STATIC_JS.read_text()
            + f"\nprocess.stdout.write(JSON.stringify({json.dumps(values)}.map(v => {function}(v))));"
        )
        run = subprocess.run(["node", "-"], input=script, capture_output=True, text=True, check=True)
        return json.loads(run.stdout)

    def test_a_copied_cell_is_neutralised_as_an_export_cell_is(self):
        values = FORMULAS + PLAIN
        self.assertEqual(self._js("neutralise", values), [neutralise(value) for value in values])

    def test_a_formula_is_copied_with_a_leading_quote_mark(self):
        self.assertEqual(self._js("escapeCSV", ["=SUM(A2:A3)*10", "-5"]), ["'=SUM(A2:A3)*10", "-5"])

    def test_a_tab_inside_a_value_stays_in_its_cell(self):
        self.assertEqual(self._js("escapeCSV", ["plain\t@SUM(1+1)"]), ["plain @SUM(1+1)"])

    def test_paste_gives_back_what_copy_neutralised(self):
        values = FORMULAS + PLAIN + ["'=already quoted", "'plain"]
        copied = self._js("neutralise", values)
        self.assertEqual(self._js("restoreNeutralised", copied), values)
