from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from ..ui import search
from ..ui.search import search_callback
from .urls import CALLS, search_site

URLS = "superapp.apps.admin_portal.tests.urls"
SIDEBAR = {
    "SIDEBAR": {
        "navigation": [
            {
                "title": "Tools",
                "items": [
                    {"title": "Group report", "link": "/portal/group-report/"},
                    {"title": "Group secrets", "link": "/portal/secrets/", "permission": lambda request: False},
                    {
                        # unfold's own search lists the model already
                        "title": "Groups",
                        "link": "/search-test/auth/group/",
                        "permission": lambda request: request.user.has_perm("auth.view_group"),
                    },
                ],
            }
        ]
    }
}


def _user(name, *permissions, **flags):
    user_model = get_user_model()
    value = f"{name}@example.com" if "email" in user_model.USERNAME_FIELD else name
    user = user_model.objects.create(**{user_model.USERNAME_FIELD: value, "is_active": True, **flags})
    for codename in permissions:
        user.user_permissions.add(Permission.objects.get(content_type__app_label="auth", codename=codename))
    return get_user_model().objects.get(pk=user.pk)  # fresh permission cache


@override_settings(ROOT_URLCONF=URLS, UNFOLD=SIDEBAR)
@mock.patch.object(search, "_site", lambda: search_site)
class SearchCallbackTests(TestCase):
    def _search(self, user, term):
        request = RequestFactory().get("/search-test/search/", {"s": term})
        request.user = user
        return [(result.title, result.description, result.link) for result in search_callback(request, term)]

    def test_superuser_finds_pages_new_and_actions(self):
        found = self._search(_user("root", is_staff=True, is_superuser=True), "group")
        changelist = reverse("search_test:auth_group_changelist")
        self.assertEqual(
            found,
            [
                ("Group report", "Tools", "/portal/group-report/"),
                ("New group", "Groups", reverse("search_test:auth_group_add")),
                # changes something and runs on GET (POST-only off): the list, never the action's URL
                ("Recount members", "Groups", changelist),
                ("Open report", "Groups", reverse("search_test:auth_group_open_report")),
                ("Purge all", "Groups", changelist),
            ],
        )

    def test_limited_staff_user_sees_less(self):
        found = self._search(_user("viewer", "view_group", is_staff=True), "group")
        self.assertEqual(
            [title for title, _description, _link in found], ["Group report", "Recount members", "Open report"]
        )

    def test_without_view_permission_only_pages(self):
        self.assertEqual(
            self._search(_user("nobody", is_staff=True), "group"), [("Group report", "Tools", "/portal/group-report/")]
        )

    def test_matches_action_titles(self):
        found = self._search(_user("root", is_staff=True, is_superuser=True), "recount")
        self.assertEqual([title for title, _d, _l in found], ["Recount members"])

    def test_not_for_inactive_or_non_staff_users_or_empty_terms(self):
        self.assertEqual(self._search(_user("plain"), "group"), [])
        self.assertEqual(self._search(_user("gone", is_staff=True, is_active=False), "group"), [])
        self.assertEqual(self._search(_user("root", is_staff=True, is_superuser=True), "  "), [])

    def test_post_only_actions_link_to_the_confirmation(self):
        admin = search_site._registry[Group]
        with mock.patch.object(type(admin), "post_only_actions", True):
            root = _user("root", is_staff=True, is_superuser=True)
            found = {title: link for title, _d, link in self._search(root, "recount")}
        self.assertEqual(found["Recount members"], reverse("search_test:auth_group_recount_members"))

    def test_palette_never_runs_an_action(self):
        CALLS.clear()
        self._search(_user("root", is_staff=True, is_superuser=True), "group")
        self.assertEqual(CALLS, [])


@override_settings(ROOT_URLCONF=URLS)
class SearchEndpointTests(TestCase):
    """The callback through unfold's own command search view (the palette's endpoint)."""

    def test_unfold_search_view_includes_the_callback_results(self):
        user = _user("root", is_staff=True, is_superuser=True)
        self.client.force_login(user)
        unfold = {"COMMAND": {"search_callback": "superapp.apps.admin_portal.ui.search.search_callback"}, **SIDEBAR}
        with override_settings(UNFOLD=unfold), mock.patch.object(search, "_site", lambda: search_site):
            response = self.client.get(reverse("search_test:search"), {"s": "recount"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Recount members")
