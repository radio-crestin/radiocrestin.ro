"""The shell's tools (settings-shell.md "For our admin" 9): the Create menu's lines and "c" chords, the "?" shortcuts
drawer with its "g" chords and its switch, the settings gear, a notification's ×, the default favicon and the search
palette's groups."""

from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.template import Context, Template
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from unfold.dataclasses import SearchResult

from ..notifications import notify
from ..notifications.models import Notification
from ..package import here
from ..templatetags import ui_shell
from ..templatetags.ui import ui_highlight, ui_rows
from ..ui import preferences, search
from ..ui.favicon import favicon_svg
from .urls import search_site

URLS = here(".tests.urls")
HTMX = {"HTTP_HX_REQUEST": "true"}


def _user(name, **flags):
    user_model = get_user_model()
    value = f"{name}@example.com" if "email" in user_model.USERNAME_FIELD else name
    return user_model.objects.create(**{user_model.USERNAME_FIELD: value, "is_active": True, "is_staff": True, **flags})


def _request(user):
    request = RequestFactory().get("/portal/")
    request.user = user
    return request


class ChordKeyTests(SimpleTestCase):
    def test_a_first_letter_else_another_letter_each_once(self):
        self.assertEqual(ui_shell.chord_keys(["Payments", "Payouts", "Customers"]), ["p", "a", "c"])
        self.assertEqual(ui_shell.chord_keys(["Tax rates", "Taxes"], taken={"t"}), ["r", "a"])
        self.assertEqual(ui_shell.chord_keys(["ab", "ab", "ab"]), ["a", "b", ""])
        self.assertEqual(ui_shell.chord_keys(["Product", "Price", "Invoice"]), ["p", "r", "i"])

    def test_ui_within(self):
        self.assertTrue(ui_shell.ui_within("/portal/settings/mail/", "/portal/settings/"))
        self.assertTrue(ui_shell.ui_within("/portal/settings/", "/portal/settings/"))
        self.assertFalse(ui_shell.ui_within("/portal/payments/", "/portal/settings/"))
        self.assertFalse(ui_shell.ui_within("/portal/", ""))


@override_settings(ROOT_URLCONF=URLS)
@mock.patch.object(search, "_site", lambda: search_site)
class CreateEntryTests(TestCase):
    def _entries(self, user):
        return ui_shell.ui_create_entries(Context({"request": _request(user), "sidebar_navigation": []}))

    def test_the_line_the_chord_and_the_container_come_from_the_model_admin(self):
        model_admin = search_site._registry[Group]
        root = _user("root", is_superuser=True)
        with mock.patch.object(model_admin, "ui_create_description", "People who share permissions", create=True):
            entry = self._entries(root)[0]
        self.assertEqual((entry["key"], entry["description"], entry["container"]), ("g", "People who share permissions", "drawer"))
        with mock.patch.object(model_admin, "ui_editor", "document", create=True):
            request = _request(root)
            self.assertEqual(ui_shell.ui_create_entries(Context({"request": request}))[0]["container"], "page")

    def test_worked_out_once_per_request(self):
        request = _request(_user("root", is_superuser=True))
        first = ui_shell.ui_create_entries(Context({"request": request}))
        with mock.patch.object(search, "creatable", side_effect=AssertionError("asked again")):
            self.assertIs(ui_shell.ui_create_entries(Context({"request": request})), first)


class GoShortcutTests(TestCase):
    def _go(self, sidebar, user=None):
        user = user or _user("root", is_superuser=True)
        return ui_shell.ui_go_shortcuts(Context({"request": _request(user), "sidebar_navigation": sidebar}))

    def test_home_settings_then_the_sidebars_pages(self):
        sidebar = [{"items": [
            {"title": "Payments", "link": "/portal/p/", "ui_children": [{"title": "Disputes", "link": "/portal/d/"}]},
            {"title": "Payouts", "link": "/portal/o/", "shortcut": "O"},
            {"title": "Hidden", "link": "#"},
        ]}]  # fmt: skip
        found = {entry["title"]: entry["key"] for entry in self._go(sidebar)}
        self.assertEqual(found, {"Home": "h", "Settings": ",", "Payments": "p", "Disputes": "d", "Payouts": "o"})

    def test_nothing_for_somebody_outside_the_admin(self):
        self.assertEqual(self._go([], _user("plain", is_staff=False)), [])


@override_settings(ROOT_URLCONF=URLS)
class ShortcutsDrawerTests(TestCase):
    def setUp(self):
        self.user = _user("shell-admin", is_superuser=True)
        self.client.force_login(self.user)
        Group.objects.create(name="Editors")

    def _body(self, path=None):
        response = self.client.get(path or reverse("theme_test:auth_group_changelist"))
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def _map(self):
        return self._body().split('<div id="ui-keys"')[1].split("</div>")[0]

    def test_every_page_carries_the_keys_map(self):
        keys = self._map()
        self.assertIn(f'data-url="{reverse("admin:ui_shortcuts")}"', keys)
        self.assertIn('data-enabled="on"', keys)
        self.assertIn(f'data-chord="g ," href="{reverse("admin:settings")}"', keys)

    def test_the_drawer_in_a_container_and_as_a_page(self):
        url = reverse("admin:ui_shortcuts")
        drawer = self.client.get(url, HTTP_HX_REQUEST="true", HTTP_X_UI_CONTAINER="drawer")
        self.assertContains(drawer, "data-ui-frame")
        self.assertContains(drawer, 'data-ui-size="sm"')
        self.assertNotContains(drawer, "<html")
        self.assertContains(drawer, 'id="ui-keys-on" checked')
        self.assertContains(drawer, f'hx-post="{reverse("admin:ui_preferences")}"')
        self.assertContains(drawer, "Navigation")
        page = self.client.get(url)
        self.assertContains(page, "<html")
        self.assertContains(page, "Enable keyboard shortcuts")

    def test_the_switch_is_the_persons_preference(self):
        url = reverse("admin:ui_preferences")
        self.assertEqual(self.client.post(url, {"shortcuts": ["off"]}, **HTMX).status_code, 204)
        self.assertEqual(preferences.stored(self.user)["shortcuts"], "off")
        self.assertIn('data-enabled="off"', self._map())
        drawer = self.client.get(reverse("admin:ui_shortcuts"), HTTP_X_UI_CONTAINER="drawer")
        self.assertNotContains(drawer, 'id="ui-keys-on" checked')
        self.client.post(url, {"shortcuts": ["off", "on"]}, **HTMX)  # the hidden "off", then the ticked box
        self.assertEqual(preferences.stored(self.user)["shortcuts"], "on")
        self.assertEqual(self.client.post(url, {"shortcuts": "sometimes"}, **HTMX).status_code, 400)

    def test_the_settings_gear_is_current_on_settings_pages_only(self):
        gear = 'class="el-icon-btn el-top-settings" href="{}" aria-current="page"'.format(reverse("admin:settings"))
        self.assertNotIn(gear, self._body())
        self.assertIn(gear, self._body(reverse("admin:settings")))

    def test_the_create_menu_entries_open_in_the_drawer_with_their_chord(self):
        body = self._body()
        menu = body.split('class="el-pop el-create-pop')[1].split("Search all")[0]
        self.assertIn("data-ui-drawer", menu)
        self.assertIn('data-chord="c ', menu)


@override_settings(ROOT_URLCONF=URLS)
class DismissTests(TestCase):
    def setUp(self):
        self.ada = _user("ada")
        self.bob = _user("bob")
        self.client.force_login(self.ada)
        self.mine = notify(self.ada, "Payout failed")[0]
        self.theirs = notify(self.bob, "Export ready")[0]

    def test_dismissing_removes_it_and_the_panel_comes_back_without_it(self):
        url = reverse("admin:notifications_dismiss", args=(self.mine.pk,))
        response = self.client.post(url, {"panel": "1"}, **HTMX)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Payout failed")
        self.assertContains(response, 'id="ui-bell-state"')  # the bell's new state, out of band
        self.assertFalse(Notification.objects.filter(pk=self.mine.pk).exists())

    def test_from_the_page_or_a_form_back_to_the_page(self):
        url = reverse("admin:notifications_dismiss", args=(self.mine.pk,)) + "?kind=update"
        response = self.client.post(url)
        self.assertRedirects(response, reverse("admin:notifications") + "?kind=update", fetch_redirect_response=False)

    def test_only_ones_own_by_post(self):
        theirs = reverse("admin:notifications_dismiss", args=(self.theirs.pk,))
        self.assertEqual(self.client.post(theirs).status_code, 404)
        self.assertEqual(self.client.get(reverse("admin:notifications_dismiss", args=(self.mine.pk,))).status_code, 405)
        self.assertTrue(Notification.objects.filter(pk=self.theirs.pk).exists())

    def test_each_row_has_its_dismiss_button(self):
        panel = self.client.get(reverse("admin:notifications_panel"), **HTMX)
        self.assertContains(panel, reverse("admin:notifications_dismiss", args=(self.mine.pk,)))
        self.assertContains(panel, 'hx-target="#ui-notif-panel"')
        page = self.client.get(reverse("admin:notifications"))
        self.assertContains(page, 'hx-target="#ui-content"')


@override_settings(ROOT_URLCONF=URLS)
class FaviconTests(TestCase):
    def test_the_sites_mark_when_the_project_names_none(self):
        body = self.client.get(reverse("admin:login")).content.decode()
        self.assertIn(f'<link rel="icon" href="{reverse("admin:ui_favicon")}" type="image/svg+xml"', body)
        response = self.client.get(reverse("admin:ui_favicon"))
        self.assertEqual(response["Content-Type"], "image/svg+xml")
        self.assertIn("public", response["Cache-Control"])
        self.assertIn("<svg", response.content.decode())

    def test_the_accent_colours_the_tile(self):
        self.assertIn('fill="#0072E9"', favicon_svg("settings", "#0072E9"))
        self.assertIn('fill="#314EF4"', favicon_svg("nope", "#314EF4"))  # an unknown symbol: the default

    def test_a_projects_own_favicons_are_kept(self):
        from ..sites import superapp_admin_site

        with mock.patch.object(superapp_admin_site, "_get_favicons", return_value=[{"rel": "icon", "href": "/f.png"}]):
            body = self.client.get(reverse("admin:login")).content.decode()
        self.assertIn('href="/f.png"', body)
        self.assertNotIn(reverse("admin:ui_favicon"), body)


class PaletteGroupTests(SimpleTestCase):
    def test_go_to_first_as_paths_then_the_kinds_in_order(self):
        results = [
            SearchResult(title="Invoices", description="Billing", link="/i/", icon="receipt"),
            SearchResult(title="Settings › Tax", description="Go to", link="/s/tax/", icon="gear"),
            SearchResult(title="New invoice", description="Invoices", link="/i/add/", icon="add"),
            SearchResult(title="Settings › Mail", description="Go to", link="/s/mail/", icon="gear"),
        ]
        rows = ui_rows(results)
        self.assertEqual([row["link"] for row in rows], ["/s/tax/", "/s/mail/", "/i/", "/i/add/"])
        self.assertEqual([row["ui_index"] for row in rows], [1, 2, 3, 4])
        self.assertEqual((rows[0]["crumbs"], rows[0]["name"]), (["Settings"], "Tax"))
        self.assertEqual((rows[2]["crumbs"], rows[2]["name"]), ([], "Invoices"))

    def test_the_words_typed_are_marked_and_the_rest_escaped(self):
        self.assertEqual(str(ui_highlight("Tax <b>rates</b>", "TAX")), '<mark class="el-pal-mark">Tax</mark> &lt;b&gt;rates&lt;/b&gt;')
        self.assertEqual(str(ui_highlight("a.b", "")), "a.b")
        self.assertEqual(str(ui_highlight("a+b", "+")), 'a<mark class="el-pal-mark">+</mark>b')

    def test_the_list_draws_breadcrumbs(self):
        html = Template('{% include "ui/shell/palette_list.html" %}').render(Context({
            "results": [SearchResult(title="Settings › Mail", description="Go to", link="/s/", icon="gear")],
            "offset": 0, "search_term": "mail",
        }))  # fmt: skip
        self.assertIn('<span class="el-pal-crumb">Settings</span>', html)
        self.assertIn('<span class="el-pal-name"><mark class="el-pal-mark">Mail</mark></span>', html)
