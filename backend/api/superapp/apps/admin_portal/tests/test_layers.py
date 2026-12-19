"""What an app puts over every page (ui/layers.py): a layer's classes on <html>, and an app's own that draws no layer
(register_html_class: centred lists for the people it chooses)."""

from unittest import mock

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from ..package import here
from ..ui import layers


def _centred_for_ada(request):
    return layers.LISTS_CENTRED if getattr(request.user, "username", "") == "ada" else ""


class HtmlClassTests(TestCase):
    def setUp(self):
        patched = mock.patch.object(layers, "_HTML_CLASSES", [])
        patched.start()
        self.addCleanup(patched.stop)

    def _request(self, username):
        request = RequestFactory().get("/")
        request.user = get_user_model()(username=username, is_staff=True)
        return request

    def test_an_app_chooses_by_the_person_and_registering_twice_adds_nothing(self):
        layers.register_html_class(_centred_for_ada)
        layers.register_html_class(_centred_for_ada)
        self.assertEqual(layers.html_classes(self._request("ada")), "el-lists-centred")
        self.assertEqual(layers.html_classes(self._request("ben")), "")

    def test_a_held_account_gets_none(self):
        layers.register_html_class(_centred_for_ada)
        with mock.patch(here(".ui.shell.held"), return_value=True):
            self.assertEqual(layers.html_classes(self._request("ada")), "")

    @override_settings(LANGUAGE_CODE="en")
    def test_the_page_has_it_from_the_first_paint(self):
        layers.register_html_class(_centred_for_ada)
        ada = get_user_model().objects.create(username="ada", email="ada@example.com", is_staff=True,
                                              is_superuser=True)  # fmt: skip
        self.client.force_login(ada)
        page = self.client.get(reverse("admin:admin_portal_auditevent_changelist")).content.decode()
        self.assertRegex(page, r'<html [^>]*class="[^"]*\bel-lists-centred\b')
