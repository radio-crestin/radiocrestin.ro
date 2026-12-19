"""The shell (themes/dashboard/DESIGN_SYSTEM.md §7): the sidebar's rail, the top bar's Create menu and help, the page
header's crumbs, the boosted page change's skeletons, the setup guide and the keyboard shortcuts dialog."""

from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.template import Context, Template
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import resolve, reverse
from unfold.dataclasses import DropdownItem
from unfold.sites import UnfoldAdminSite

from .. import sites
from ..package import here
from ..templatetags import ui_shell
from ..ui import search, shell
from ..ui.pages import Crumb
from .urls import search_site

URLS = here(".tests.urls")


def _user(name, *permissions, **flags):
    user_model = get_user_model()
    value = f"{name}@example.com" if "email" in user_model.USERNAME_FIELD else name
    user = user_model.objects.create(**{user_model.USERNAME_FIELD: value, "is_active": True, **flags})
    for codename in permissions:
        user.user_permissions.add(Permission.objects.get(content_type__app_label="auth", codename=codename))
    return user_model.objects.get(pk=user.pk)  # fresh permission cache


def _request(user):
    request = RequestFactory().get("/portal/")
    request.user = user
    return request


@override_settings(ROOT_URLCONF=URLS)
@mock.patch.object(search, "_site", lambda: search_site)
class CreateMenuTests(TestCase):
    """The Create menu lists "New <model>" only for what the person may add, the sidebar's models first."""

    def _entries(self, user, sidebar=None):
        return ui_shell.ui_create_entries(Context({"request": _request(user), "sidebar_navigation": sidebar or []}))

    def test_a_superuser_may_create_a_group(self):
        entries = self._entries(_user("root", is_staff=True, is_superuser=True))
        add = reverse("search_test:auth_group_add")
        self.assertEqual(
            entries, [{"title": "New group", "link": add, "key": "g", "container": "drawer", "description": ""}]
        )

    def test_without_the_add_permission_nothing(self):
        self.assertEqual(self._entries(_user("viewer", "view_group", is_staff=True)), [])
        adder = _user("adder", "view_group", "add_group", is_staff=True)
        self.assertEqual(self._entries(adder)[0]["title"], "New group")

    def test_not_for_a_held_account_or_a_non_staff_user(self):
        root = _user("root", is_staff=True, is_superuser=True)
        request = _request(root)
        shell.hold(request, True)
        self.assertEqual(ui_shell.ui_create_entries(Context({"request": request})), [])
        self.assertEqual(self._entries(_user("plain")), [])

    def test_the_sidebars_models_come_first(self):
        links = ui_shell._sidebar_links(
            [{"items": [{"link": "/a/", "ui_children": [{"link": "/b/?q=1"}]}, {"link": "#"}]}]
        )
        self.assertEqual(links, ["/a/", "/b/"])


class SidebarGroupTests(SimpleTestCase):
    """A sidebar group is drawn open while the current page is in it or the person left it open (their ui_nav_open
    cookie, which shell.js keeps in step with the screen), so a page change never closes it and opens it again."""

    def _group(self, cookie=None, active=False):
        request = RequestFactory().get("/portal/")
        if cookie is not None:
            request.COOKIES["ui_nav_open"] = cookie
        item = {"title": "Product catalogue", "items": [{"title": "Products", "active": active}, "not an item"]}
        return sites._with_children(item, sites._open_groups(request))

    def test_closed_unless_current_or_left_open(self):
        group = self._group()
        self.assertEqual((group["ui_tree_id"], group["ui_open"], group["ui_current"]), ("product-catalogue", False, False))
        self.assertEqual(len(group["ui_children"]), 1)

    def test_the_current_pages_group_is_open(self):
        group = self._group(active=True)
        self.assertEqual((group["ui_open"], group["ui_current"]), (True, True))

    def test_a_group_the_person_left_open_stays_open(self):
        group = self._group(cookie="billing.product-catalogue")
        self.assertEqual((group["ui_open"], group["ui_current"]), (True, False))
        self.assertFalse(self._group(cookie="billing")["ui_open"])
        self.assertFalse(self._group(cookie="")["ui_open"])


@override_settings(ROOT_URLCONF=URLS)
class ShellTagTests(TestCase):
    def test_skeleton_for_a_link(self):
        self.assertEqual(ui_shell.ui_skeleton_for(reverse("theme_test:auth_group_changelist")), "table")
        self.assertEqual(ui_shell.ui_skeleton_for(reverse("theme_test:auth_group_change", args=[1])), "detail")
        self.assertEqual(ui_shell.ui_skeleton_for(reverse("theme_test:index")), "overview")
        self.assertEqual(ui_shell.ui_skeleton_for("/nowhere/at/all/"), "page")
        self.assertEqual(ui_shell.ui_skeleton_for("https://example.com/"), "page")

    def test_help_url(self):
        self.assertEqual(ui_shell.ui_help_url(), "")
        with override_settings(SUPERAPP_HELP_URL="https://docs.example.com/"):
            self.assertEqual(ui_shell.ui_help_url(), "https://docs.example.com/")


class GuideAndCrumbTests(SimpleTestCase):
    def test_guide_state(self):
        steps = [{"title": "One", "done": True}, {"title": "Two"}, {"title": "Three", "done": False}]
        state = ui_shell.ui_guide({"id": "x", "steps": steps})
        self.assertEqual((state["done"], state["total"], state["percent"]), (1, 3, 33))
        self.assertEqual(state["next"]["title"], "Two")
        self.assertIsNone(ui_shell.ui_guide({"steps": [{"title": "One", "done": True}]})["next"])
        self.assertEqual(ui_shell.ui_guide(None)["total"], 0)

    def test_crumbs_are_ancestors_only(self):
        crumbs = [Crumb("Orders", "/orders/"), Crumb("Order 7", "/orders/7/"), Crumb("History")]
        self.assertEqual(ui_shell.ui_ancestors(crumbs), crumbs[:2])
        self.assertEqual(ui_shell.ui_ancestors([Crumb("Order 7")]), [])
        self.assertEqual(ui_shell.ui_ancestors(None), [])

    def test_the_account_pages_bring_their_own_crumbs(self):
        heading = ui_shell.ui_heading(Context({"account_crumbs": [{"title": "Account", "link": "/a/"}, Crumb("Keys")]}))
        self.assertEqual([part["title"] for part in heading["crumbs"]], ["Account"])
        self.assertEqual(heading["title"], "Keys")

    def test_the_guide_shows_only_while_a_step_is_left(self):
        template = Template('{% include "ui/components/setup_guide.html" with guide=guide %}')
        left = {"id": "billing", "title": "Set up billing", "steps": [{"title": "Add a product", "url": "/p/"}]}
        html = template.render(Context({"guide": left}))
        self.assertIn('x-data="elSetupGuide" data-guide="billing"', html)
        self.assertIn('<progress class="el-guide-bar" value="0" max="1"', html)
        self.assertIn('href="/p/">Add a product</a>', html)
        done = {"id": "billing", "title": "Set up billing", "steps": [{"title": "Add a product", "done": True}]}
        self.assertNotIn("el-guide", template.render(Context({"guide": done})))


@override_settings(ROOT_URLCONF=URLS)
class ShellPageTests(TestCase):
    """The shell around an admin page, for a signed-in superuser."""

    def setUp(self):
        self.client.force_login(_user("shell-admin", is_staff=True, is_superuser=True))
        Group.objects.create(name="Editors")

    def _body(self, name="theme_test:auth_group_changelist", **headers):
        response = self.client.get(reverse(name), headers=headers)
        self.assertEqual(response.status_code, 200, response.content[:500])
        return response.content.decode()

    def test_the_rail_comes_from_the_persons_cookie(self):
        self.assertNotIn("el-rail", self._body().split('id="page"')[1][:80])
        self.client.cookies["ui_sidebar"] = "rail"
        self.assertIn('class="el-app el-rail', self._body())

    def test_unfolds_rail_setting_starts_the_rail_until_the_person_chooses(self):
        def page_and_handle():
            body = self._body()
            return body.split('id="page"')[1][:80], body.split('class="el-rail-handle"')[1].split(">")[0]

        unfold = {**settings.UNFOLD, "SIDEBAR": {**settings.UNFOLD.get("SIDEBAR", {}), "rail": True}}
        with override_settings(UNFOLD=unfold):
            page, handle = page_and_handle()
            self.assertIn("el-rail", page)
            self.assertIn('aria-expanded="false"', handle)
            self.client.cookies["ui_sidebar"] = "full"  # expanded with the handle: that choice wins
            page, handle = page_and_handle()
            self.assertNotIn("el-rail", page)
            self.assertIn('aria-expanded="true"', handle)

    def test_stripes_handle_switches_the_rail(self):
        # On the sidebar's edge instead of a "Collapse [" row: a button naming what it does, its state in
        # aria-expanded (the full sidebar), "[" too, and the tooltip saying what a click does next.
        body = self._body()
        handle = body.split('class="el-rail-handle"')[1].split("</button>")[0]
        self.assertIn('aria-label="Toggle navigation menu"', handle)
        self.assertIn('aria-expanded="true"', handle)
        self.assertIn('aria-controls="nav-sidebar"', handle)
        self.assertIn('aria-keyshortcuts="["', handle)
        self.assertIn('data-tip="Collapse"', handle)
        self.assertNotIn("el-rail-btn", body)
        self.client.cookies["ui_sidebar"] = "rail"
        handle = self._body().split('class="el-rail-handle"')[1].split("</button>")[0]
        self.assertIn('aria-expanded="false"', handle)
        self.assertIn('data-tip="Expand"', handle)

    def _switcher(self):
        return self._body().split('<div class="el-switch"')[1].split('<div class="el-side-nav"')[0]

    def test_without_other_places_the_switcher_only_links_to_the_start_page(self):
        # One tenant, nothing to switch to: no chevron, no menu (and never a "View site").
        switcher = self._switcher()
        self.assertIn(f'<a class="el-switch-btn" href="{reverse("theme_test:index")}"', switcher)
        self.assertNotIn("aria-haspopup", switcher)
        self.assertNotIn("el-switch-chev", switcher)
        self.assertNotIn('role="menu"', switcher)
        self.assertNotIn("View site", switcher)

    def test_other_places_to_switch_to_make_it_a_menu(self):
        tenants = [DropdownItem(title="North branch", link="/north/", icon=None, attrs=None)]
        with mock.patch.object(UnfoldAdminSite, "_get_site_dropdown_items", return_value=tenants):
            switcher = self._switcher()
        self.assertIn('aria-haspopup="menu"', switcher)
        self.assertIn("el-switch-chev", switcher)
        menu = switcher.split('role="menu"')[1]
        self.assertIn(">Overview<", menu)
        self.assertIn('href="/north/"', menu)
        self.assertIn(">North branch<", menu)
        self.assertNotIn("View site", menu)

    def test_the_account_menus_theme_is_one_row_of_icons_that_closes_it(self):
        # Three words side by side don't fit the 208 px the sidebar allows: icons, named for screen readers and by
        # their tooltips; a pick closes the menu.
        row = self._body().split('<div class="el-acct-theme">')[1].split('<div class="el-pop-sep"')[0]
        self.assertIn('<span class="el-acct-theme-label" id="ui-acct-theme">Theme</span>', row)
        self.assertIn('aria-labelledby="ui-acct-theme" x-on:click="close(true)"', row)
        for name in ("Light", "Dark", "System"):
            with self.subTest(name):
                self.assertIn(f'aria-label="{name}" data-tip="{name}"', row)
                self.assertNotIn(f">{name}<", row)

    def test_the_top_bar(self):
        body = self._body()
        self.assertIn('class="el-search"', body)
        self.assertIn('aria-keyshortcuts="Meta+K Control+K /"', body)
        self.assertIn('<div id="ui-keys" hidden', body)  # the keys' map ("?" opens the shortcuts drawer)
        self.assertIn('id="ui-skel-table"', body)

    def test_a_boosted_page_change_leaves_the_shell_out(self):
        body = self._body(**{"HX-Request": "true", "HX-Boosted": "true", "HX-Target": "main-content"})
        self.assertNotIn('id="nav-sidebar"', body)
        self.assertNotIn('id="ui-top"', body)
        self.assertNotIn("ui-skel-", body)

    def test_unfolds_own_pages_get_the_admins_breadcrumbs(self):
        body = self._body("eval_test:auth_group_changelist")
        header = body.split('class="el-page-header el-legacy-ph"')[1].split("</header>")[0]
        self.assertNotIn("el-crumbs", header)  # a list is a top-level page: no breadcrumbs, never the app
        self.assertIn('<h1 class="el-title">Groups</h1>', header)
        # Unfold's form: the list's crumb (not the app's), then the page's title.
        request = RequestFactory().get(reverse("eval_test:auth_group_add"))
        request.user = get_user_model().objects.get(username="shell-admin")
        request.resolver_match = resolve(request.path)
        heading = ui_shell.ui_heading(Context({"request": request, "add": True, "title": "Add group",
                                               "opts": Group._meta}))  # fmt: skip
        self.assertEqual([(part["title"], part["link"]) for part in heading["crumbs"]],
                         [("Groups", reverse("eval_test:auth_group_changelist"))])  # fmt: skip
        self.assertEqual(heading["title"], "Add group")


class SignInPageTests(TestCase):
    """The sign-in page and the error pages share the theme's card (admin_portal/layouts/auth.html)."""

    def test_the_sign_in_page(self):
        body = self.client.get(reverse("admin:login")).content.decode()
        self.assertIn('<div class="el-auth-card">', body)
        self.assertIn("Sign in to ", body)
        self.assertIn('class="el-input el-input-lg"', body)
        self.assertIn('class="el-btn el-btn-primary el-auth-submit"', body)

    def test_allauth_guards_the_sign_in_only_when_its_accounts_are_installed(self):
        from django.apps import apps  # noqa: PLC0415

        guarded = "login" in vars(sites.superapp_admin_site)  # secure_admin_login wraps the site's own view
        self.assertEqual(guarded, apps.is_installed("allauth.account"))

    def test_a_failed_sign_in_says_so_above_the_fields(self):
        response = self.client.post(reverse("admin:login"), {"username": "nobody@example.com", "password": "wrong"})
        self.assertContains(response, 'class="el-auth-err" role="alert"')

    @override_settings(SUPERAPP_THEME="unfold")
    def test_error_pages_carry_the_projects_theme(self):
        from ..errors import page_not_found  # noqa: PLC0415

        body = page_not_found(RequestFactory().get("/missing/")).content.decode()
        self.assertIn('data-theme="unfold"', body)
        self.assertIn('<div class="el-auth-card">', body)
