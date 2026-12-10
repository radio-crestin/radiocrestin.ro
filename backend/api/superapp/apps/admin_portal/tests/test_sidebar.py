from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, TestCase, override_settings

from ..sites import superapp_admin_site


def _sidebar(navigation):
    request = RequestFactory().get("/portal/")
    request.user = AnonymousUser()
    with override_settings(UNFOLD={"SIDEBAR": {"navigation": navigation}}):
        return superapp_admin_site.get_sidebar_list(request)


class SidebarTests(TestCase):
    def test_callable_titles_and_permissions(self):
        [group] = _sidebar(
            [
                {
                    "title": "Tools",
                    "items": [
                        {"title": lambda request: f"Hello {request.path}", "link": "/portal/a/"},
                        {"title": "Hidden", "link": "/portal/b/", "permission": lambda request: False},
                    ],
                }
            ]
        )
        self.assertEqual([item["title"] for item in group["items"]], ["Hello /portal/"])

    def test_group_without_visible_items_is_dropped(self):
        navigation = [{"title": "Empty", "items": [{"title": "x", "link": "/x/", "permission": lambda r: False}]}]
        self.assertEqual(_sidebar(navigation), [])

    def test_nested_items_get_the_same_treatment(self):
        [group] = _sidebar(
            [
                {
                    "title": "Tools",
                    "items": [
                        {
                            "title": "Parent",
                            "link": "/portal/parent/",
                            "items": [
                                {"title": lambda request: "Child", "link": "/portal/child/"},
                                {"title": "Secret", "link": "/portal/secret/", "permission": lambda request: False},
                            ],
                        }
                    ],
                }
            ]
        )
        self.assertEqual([item["title"] for item in group["items"][0]["items"]], ["Child"])
