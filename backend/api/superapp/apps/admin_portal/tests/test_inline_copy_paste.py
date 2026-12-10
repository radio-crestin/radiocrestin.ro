import re

from django.contrib.auth.models import Group
from django.test import TestCase, override_settings
from django.urls import reverse

from ..admin import SuperAppTabularInline
from .test_post_actions import _user

URLS = "superapp.apps.admin_portal.tests.urls"


@override_settings(ROOT_URLCONF=URLS)
class InlineCopyPasteTests(TestCase):
    """SuperAppTabularInline renders unfold's tabular inline unchanged, plus the CSV buttons when asked for."""

    @classmethod
    def setUpTestData(cls):
        cls.group = Group.objects.create(name="Reviewers")
        cls.boss = _user("boss", is_staff=True, is_superuser=True)
        cls.boss.groups.add(cls.group)

    def setUp(self):
        self.client.force_login(self.boss)

    def _change_form(self, site):
        return self.client.get(reverse(f"{site}:auth_group_change", args=[self.group.pk]))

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
        response = self._change_form("plain_inline_test")
        self.assertContains(response, 'data-inline-type="tabular"')
        self.assertNotContains(response, "data-inline-copy-paste")
        self.assertNotContains(response, "export-tabularinline")

    def test_the_inline_uses_the_wrapper_template(self):
        self.assertEqual(SuperAppTabularInline.template, "admin_portal/edit_inline/tabular.html")
