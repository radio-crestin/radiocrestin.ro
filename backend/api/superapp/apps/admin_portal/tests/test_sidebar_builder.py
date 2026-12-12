from pathlib import Path

from django.test import RequestFactory, SimpleTestCase, override_settings

from .. import settings as admin_portal_settings
from ..package import here
from ..sidebar import TOGGLE_LINK, add_sidebar_item, allowed, register_sidebar_group
from ..sites import superapp_admin_site

COUNT_CALLS = []


def unread(request):
    """A count given as an import path."""
    COUNT_CALLS.append(request.path)
    return 3


class _User:
    is_active = True
    is_staff = True
    is_authenticated = True

    def __init__(self, *permissions):
        self.permissions = set(permissions)

    def has_perm(self, permission, obj=None):
        return permission in self.permissions

    def has_perms(self, permissions, obj=None):
        return all(self.has_perm(permission) for permission in permissions)


def _main_settings(**extra):
    return {
        "BASE_DIR": Path("/app"),
        "TEMPLATES": [{"DIRS": []}],
        "INSTALLED_APPS": [],
        "MIDDLEWARE": ["django.middleware.security.SecurityMiddleware"],
        **extra,
    }


def _sidebar(unfold, user=None):
    request = RequestFactory().get("/portal/")
    request.user = user or _User()
    with override_settings(UNFOLD=unfold):
        return superapp_admin_site.get_sidebar_list(request)


def _titles(groups):
    return [(str(group["title"]), [str(item["title"]) for item in group["items"]]) for group in groups]


# Three apps as they would write their settings.py: one sorting before admin_portal, two after.
def accounts_app(main_settings):
    register_sidebar_group(main_settings, "people", "People", order=10)
    add_sidebar_item(main_settings, "people", {"title": "Users", "link": "/portal/users/"}, order=20)


def reports_app(main_settings):
    add_sidebar_item(main_settings, "people", {"title": "Invitations", "link": "/portal/invites/"}, order=10)
    add_sidebar_item(main_settings, "tools", {"title": "Exports", "link": "/portal/exports/"})


def legacy_app(main_settings):
    """The pattern apps use today: a whole group appended to the navigation."""
    main_settings.setdefault("UNFOLD", {}).setdefault("SIDEBAR", {}).setdefault("navigation", []).append(
        {"title": "Legacy", "items": [{"title": "Old page", "link": "/portal/old/"}]}
    )


def settings_app(main_settings):
    register_sidebar_group(main_settings, "admin", "Administration", order=900)
    add_sidebar_item(main_settings, "admin", {"title": "Health", "link": "/portal/health/"})


class SidebarOrderTests(SimpleTestCase):
    def _built(self, apps, **extra):
        main_settings = _main_settings(**extra)
        for app in apps:
            app(main_settings)
        return main_settings["UNFOLD"]

    def test_order_does_not_depend_on_the_order_apps_load_in(self):
        portal = admin_portal_settings.extend_superapp_settings
        first = _titles(_sidebar(self._built([accounts_app, portal, reports_app, legacy_app, settings_app])))
        second = _titles(_sidebar(self._built([settings_app, legacy_app, reports_app, portal, accounts_app])))
        self.assertEqual(first, second)
        self.assertEqual(
            first,
            [
                ("People", ["Invitations", "Users"]),
                ("Legacy", ["Old page"]),
                ("Administration", ["Health"]),
                ("Tools", ["Exports"]),  # never declared: after the declared groups
            ],
        )

    def test_only_appended_groups_stay_as_they_are(self):
        def other_legacy_app(main_settings):
            main_settings.setdefault("UNFOLD", {}).setdefault("SIDEBAR", {}).setdefault("navigation", []).append(
                {"title": "Zeta", "items": [{"title": "B", "link": "/b/"}, {"title": "A", "link": "/a/"}]}
            )

        unfold = self._built([other_legacy_app, admin_portal_settings.extend_superapp_settings, legacy_app])
        self.assertEqual(_titles(_sidebar(unfold)), [("Zeta", ["B", "A"]), ("Legacy", ["Old page"])])

    def test_project_groups_win_over_what_apps_declare(self):
        groups = [{"key": "admin", "title": "Settings", "order": 1}]
        unfold = self._built([accounts_app, settings_app], SUPERAPP_SIDEBAR_GROUPS=groups)
        self.assertEqual(_titles(_sidebar(unfold)), [("Settings", ["Health"]), ("People", ["Users"])])

    def test_group_options_are_kept(self):
        main_settings = _main_settings()
        register_sidebar_group(main_settings, "tools", "", order=5, separator=True, collapsible=True)
        add_sidebar_item(main_settings, "tools", {"title": "Exports", "link": "/portal/exports/"})
        [group] = _sidebar(main_settings["UNFOLD"])
        self.assertEqual(group["title"], "")
        self.assertTrue(group["separator"])
        self.assertTrue(group["collapsible"])


class SidebarItemTests(SimpleTestCase):
    def _one_group(self, items, user=None):
        main_settings = _main_settings()
        for item in items:
            add_sidebar_item(main_settings, "tools", item)
        groups = _sidebar(main_settings["UNFOLD"], user)
        return groups[0]["items"] if groups else []

    def test_permission_names_and_lists(self):
        items = [
            {"title": "One", "link": "/1/", "permission": "app.view_one"},
            {"title": "Both", "link": "/2/", "permission": ["app.view_one", "app.view_two"]},
            {"title": "Callable", "link": "/3/", "permission": allowed("app.view_two")},
            {"title": "Open", "link": "/4/"},
        ]
        shown = self._one_group(items, _User("app.view_one"))
        self.assertEqual([item["title"] for item in shown], ["One", "Open"])

    def test_counts(self):
        def failing(request):
            raise RuntimeError("database down")

        items = [
            {"title": "Callable", "link": "/1/", "count": lambda request: 7},
            {"title": "Path", "link": "/2/", "count": f"{__name__}.unread"},
            {"title": "Zero", "link": "/3/", "count": lambda request: 0},
            {"title": "Broken", "link": "/4/", "count": failing},
        ]
        with self.assertLogs(here(".sidebar"), "WARNING") as logs:
            shown = {item["title"]: item.get("badge") for item in self._one_group(items)}
        self.assertEqual(shown, {"Callable": "7", "Path": "3", "Zero": None, "Broken": None})
        self.assertIn("Sidebar count of 'Broken' failed", logs.output[0])

    def test_count_is_not_computed_for_hidden_items(self):
        COUNT_CALLS.clear()
        self._one_group([{"title": "Hidden", "link": "/1/", "permission": "app.nope", "count": f"{__name__}.unread"}])
        self.assertEqual(COUNT_CALLS, [])

    def test_sub_items(self):
        parent = {
            "title": "Reports",
            "items": [
                {"title": "Daily", "link": "/daily/"},
                {"title": "Secret", "link": "/secret/", "permission": "app.view_secret"},
            ],
        }
        [shown] = self._one_group([parent])
        self.assertEqual(shown["link"], TOGGLE_LINK)
        self.assertEqual([item["title"] for item in shown["items"]], ["Daily"])

    def test_parent_without_visible_sub_items_is_hidden(self):
        parent = {"title": "Reports", "items": [{"title": "Secret", "link": "/s/", "permission": "app.view_secret"}]}
        self.assertEqual(self._one_group([parent, {"title": "Other", "link": "/o/"}])[0]["title"], "Other")

    def test_titles_are_escaped(self):
        [shown] = self._one_group([{"title": "<img src=x onerror=alert(1)>", "link": "/x/"}])
        self.assertEqual(shown["title"], "&lt;img src=x onerror=alert(1)&gt;")

    def test_items_appended_after_admin_portal_ran(self):
        main_settings = _main_settings()
        admin_portal_settings.extend_superapp_settings(main_settings)
        add_sidebar_item(main_settings, "tools", {"title": "Late", "link": "/late/"})
        self.assertEqual(_titles(_sidebar(main_settings["UNFOLD"])), [("Tools", ["Late"])])
