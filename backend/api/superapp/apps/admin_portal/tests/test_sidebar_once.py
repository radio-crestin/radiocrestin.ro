"""The sidebar is built once per request (sites.py): the shell and the search palette share it, so its counts run once."""

from django.test import RequestFactory, SimpleTestCase

from ..sites import superapp_admin_site


class SidebarOncePerRequestTests(SimpleTestCase):
    def test_the_second_read_reuses_the_first(self):
        request = RequestFactory().get("/")
        built = []
        site = type(superapp_admin_site)()
        site._build_sidebar_list = lambda request: built.append(1) or [{"items": []}]
        first = site.get_sidebar_list(request)
        self.assertIs(site.get_sidebar_list(request), first)
        self.assertEqual(len(built), 1)

    def test_every_request_builds_its_own(self):
        site = type(superapp_admin_site)()
        site._build_sidebar_list = lambda request: [{"items": [], "for": id(request)}]
        one, other = RequestFactory().get("/"), RequestFactory().get("/")
        self.assertIsNot(site.get_sidebar_list(one), site.get_sidebar_list(other))
