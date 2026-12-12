"""A page an app adds to the admin as a ``{"path", "view", "name"}`` dict (sites.py ``custom_admin_page``) is an admin
page like any other: only signed-in staff reach it."""

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from ..package import here

PAGE = "/dict-pages/hello/"


@override_settings(ROOT_URLCONF=here(".tests.urls_dict_page"))
class DictPageTests(TestCase):
    def test_someone_not_signed_in_goes_to_the_sign_in_page(self):
        response = self.client.get(PAGE)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, f"/dict-pages/login/?next={PAGE}")

    def test_someone_without_staff_access_does_too(self):
        self.client.force_login(get_user_model().objects.create_user("member", "member@example.com", "x"))
        self.assertEqual(self.client.get(PAGE).status_code, 302)

    def test_staff_get_the_page(self):
        self.client.force_login(get_user_model().objects.create_user("staff", "staff@example.com", "x", is_staff=True))
        response = self.client.get(PAGE)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Hello from")
