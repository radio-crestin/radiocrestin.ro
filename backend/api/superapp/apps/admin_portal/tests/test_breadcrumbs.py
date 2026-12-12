"""Breadcrumbs (ui/crumbs.py, ui/components/breadcrumbs.html): one component in every page header, the trail of each
page type, the person's filters on the way back, and crumbs to pages the person may not open as words alone."""

import re
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from ..package import here
from ..templatetags import ui_shell
from ..ui import crumbs
from ..ui.pages import Crumb
from .urls import theme_site

URLS = here(".tests.urls")
NAV = re.compile(r'<nav class="el-crumbs" aria-label="Breadcrumbs">(.*?)</nav>', re.S)
HEADER = re.compile(r'<header class="el-page-header[^"]*"')


def _user(name, *perms, **flags):
    user = get_user_model().objects.create(username=name, is_active=True, is_staff=True, **flags)
    for codename in perms:
        user.user_permissions.add(Permission.objects.get(codename=codename))
    return get_user_model().objects.get(pk=user.pk)


def _crumbs(html):
    """The trail a page draws: (words, href or None), outermost first."""
    found = NAV.search(html)
    if found is None:
        return []
    nav = re.sub(r"<svg.*?</svg>", "", found.group(1), flags=re.S)
    return [(words, href or None) for href, words in re.findall(r'(?:<a href="([^"]*)">|<span class="el-crumb-plain">)([^<]+)', nav)]


class TrailComponentTests(SimpleTestCase):
    """The `ui_breadcrumbs` tag: ancestors only, the phone's way back, the middle of a long trail behind "…"."""

    def test_the_page_itself_is_never_a_crumb(self):
        items = ui_shell.ui_breadcrumbs([Crumb("Invoices", "/i/"), Crumb("ACME-1", "/i/1/"), Crumb("History")])["items"]
        self.assertEqual([item["label"] for item in items], ["Invoices", "ACME-1"])

    def test_a_crumb_the_person_may_not_open_stays_as_words(self):
        items = ui_shell.ui_breadcrumbs([Crumb("Products", plain=True), Crumb("Starter", plain=True)])["items"]
        self.assertEqual([(item["label"], item["href"]) for item in items], [("Products", ""), ("Starter", "")])
        self.assertTrue(items[-1]["phone"])  # a phone shows the nearest one, without "‹"
        self.assertFalse(items[-1]["back"])

    def test_a_phone_goes_back_to_the_nearest_page_it_may_open(self):
        items = ui_shell.ui_breadcrumbs([Crumb("Products", "/p/"), Crumb("Starter", plain=True)])["items"]
        self.assertEqual([item.get("phone", False) for item in items], [True, False])
        self.assertTrue(items[0]["back"])

    def test_a_long_trail_keeps_its_ends_and_puts_the_middle_in_a_menu(self):
        trail = [Crumb(f"Level {n}", f"/{n}/") for n in range(1, 6)]
        items = ui_shell.ui_breadcrumbs(trail)["items"]
        self.assertEqual(items[0]["label"], "Level 1")
        self.assertEqual([crumb["label"] for crumb in items[1]["more"]], ["Level 2", "Level 3", "Level 4"])
        self.assertEqual(items[2]["label"], "Level 5")
        self.assertEqual(len(ui_shell.ui_breadcrumbs(trail[:3])["items"]), 3)  # three fit

    def test_the_markup_is_a_named_list_with_a_back_link_and_a_menu(self):
        from django.template.loader import render_to_string

        trail = [Crumb("Settings", "/s/"), Crumb("Team", "/s/t/"), Crumb("Roles", "/s/t/r/"), Crumb("Admins", "/a/")]
        html = render_to_string("ui/components/breadcrumbs.html", ui_shell.ui_breadcrumbs(trail))
        self.assertIn('<nav class="el-crumbs" aria-label="Breadcrumbs"><ol>', html)
        self.assertIn('aria-label="Show 2 more pages"', html)
        self.assertIn('<a class="el-pop-opt" role="menuitem" tabindex="-1" href="/s/t/"', html)
        self.assertRegex(html, r'<li class="is-phone">.*<a href="/a/"><svg class="el-ic el-crumb-back"')
        self.assertNotIn("aria-current", html)  # the page itself isn't drawn
        self.assertEqual(render_to_string("ui/components/breadcrumbs.html", ui_shell.ui_breadcrumbs([])).strip(), "")

    def test_unfolds_header_parts_read_as_crumbs(self):
        items = ui_shell.ui_breadcrumbs([{"title": "groups", "link": "/g/"}, {"title": "x"}])["items"]
        self.assertEqual([(item["label"], item["href"]) for item in items], [("Groups", "/g/")])


@override_settings(ROOT_URLCONF=URLS)
class AdminTrailTests(TestCase):
    """ui/crumbs.py on a model admin: the list's crumb (its section's title or its name), the person's filters on the
    way back, and words alone where they may not go."""

    def setUp(self):
        self.admin = theme_site._registry[Group]
        self.group = Group.objects.create(name="Editors")
        self.changelist = reverse("theme_test:auth_group_changelist")
        self.change = reverse("theme_test:auth_group_change", args=[self.group.pk])

    def _request(self, user, path):
        request = RequestFactory().get(path)
        request.user = user
        from django.urls import resolve

        request.resolver_match = resolve(path.split("?")[0])
        return request

    def test_the_list_crumb_goes_back_with_the_persons_filters(self):
        request = self._request(_user("boss", is_superuser=True), f"{self.change}?_changelist_filters=q%3Ded%26o%3D1")
        self.assertEqual(crumbs.trail(self.admin, request, self.group), [Crumb("Groups", f"{self.changelist}?q=ed&o=1")])

    def test_a_section_names_the_crumb(self):
        request = self._request(_user("boss", is_superuser=True), self.change)
        with mock.patch.object(type(self.admin), "ui_section", ("People", ("auth.group",)), create=True):
            self.assertEqual(crumbs.trail(self.admin, request, self.group), [Crumb("People", self.changelist)])

    def test_a_list_the_person_may_not_view_is_words_alone(self):
        request = self._request(_user("clerk"), self.change)
        self.assertEqual(crumbs.trail(self.admin, request, self.group), [Crumb("Groups", plain=True)])
        self.assertEqual(crumbs.within(self.admin, request, self.group),
                         [Crumb("Groups", plain=True), Crumb("Editors", plain=True)])  # fmt: skip

    def test_the_admins_hook_replaces_the_trail(self):
        request = self._request(_user("boss", is_superuser=True), self.change)
        own = [Crumb("Teams", "/teams/")]
        with mock.patch.object(type(self.admin), "get_ui_breadcrumbs", return_value=own):
            self.assertEqual(crumbs.trail(self.admin, request, self.group), own)
            self.assertEqual(crumbs.within(self.admin, request, self.group), [*own, Crumb("Editors", self.change)])


@override_settings(ROOT_URLCONF=URLS)
class PageTrailTests(TestCase):
    """Each page type draws one header with its trail: the record, its history, its delete and edit pages opened as
    pages, the add page; a list has none."""

    def setUp(self):
        self.client.force_login(_user("boss", is_superuser=True))
        self.group = Group.objects.create(name="Editors")
        self.changelist = reverse("theme_test:auth_group_changelist")
        self.change = reverse("theme_test:auth_group_change", args=[self.group.pk])

    def _page(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, url)
        html = response.content.decode()
        self.assertEqual(len(HEADER.findall(html)), 1, f"{url}: one page header")
        return html

    def test_a_record_leads_back_to_its_list_as_the_person_left_it(self):
        html = self._page(f"{self.change}?_changelist_filters=q%3Ded")
        self.assertEqual(_crumbs(html), [("Groups", f"{self.changelist}?q=ed")])
        self.assertNotIn('class="el-eyebrow"', html)

    def test_a_records_sub_pages_lead_back_to_it(self):
        for url in (reverse("theme_test:auth_group_history", args=[self.group.pk]),
                    reverse("theme_test:auth_group_delete", args=[self.group.pk]), f"{self.change}?_edit=1"):  # fmt: skip
            with self.subTest(url=url):
                self.assertEqual(_crumbs(self._page(url)), [("Groups", self.changelist), ("Editors", self.change)])

    def test_the_add_page_opened_as_a_page_has_one_header(self):
        html = self._page(reverse("theme_test:auth_group_add"))
        self.assertEqual(_crumbs(html), [("Groups", self.changelist)])
        self.assertEqual(html.count('<h1 class="el-title"'), 1)

    def test_a_list_is_a_top_level_page(self):
        self.assertEqual(_crumbs(self._page(self.changelist)), [])

    def test_the_record_fetches_itself_again_with_the_lists_filters(self):
        html = self._page(f"{self.change}?_changelist_filters=q%3Ded")
        self.assertIn(f'hx-get="{self.change}?_changelist_filters=q%3Ded"', html)  # a save keeps the way back
