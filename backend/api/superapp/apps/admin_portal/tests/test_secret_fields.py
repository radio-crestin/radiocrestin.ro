"""A secret (`secret_fields`) is masked in every read-only display: the record page for anyone, the form of someone who
may only view the record, and a secret in readonly_fields. Only the form of someone who may change it holds the value,
in its masked input with reveal and copy."""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase, override_settings
from django.urls import reverse

from ..package import here
from ..widgets.secret import SECRET_MASK

EMAIL, FIRST_NAME = "ava-key@example.com", "Keyholder"


def _user(name, **fields):
    return get_user_model().objects.create(username=name, **fields)


@override_settings(ROOT_URLCONF=here(".tests.urls"))
class SecretFieldTests(TestCase):
    def setUp(self):
        owner = _user("ava", email=EMAIL, first_name=FIRST_NAME)
        self.page = reverse("secret_test:auth_user_change", args=[owner.pk])

    def _body(self, user, url):
        self.client.force_login(user)
        body = self.client.get(url).content.decode()
        self.assertIn(SECRET_MASK, body)
        return body

    def test_the_record_page_masks_them_for_anyone(self):
        body = self._body(_user("boss", is_staff=True, is_superuser=True), self.page)
        self.assertNotIn(EMAIL, body)
        self.assertNotIn(FIRST_NAME, body)

    def test_the_form_of_someone_who_may_only_view_masks_them(self):
        viewer = _user("viewer", is_staff=True)
        viewer.user_permissions.add(Permission.objects.get(content_type__app_label="auth", codename="view_user"))
        for url in (self.page, f"{self.page}?_edit=1"):
            with self.subTest(url):
                body = self._body(viewer, url)
                self.assertNotIn(EMAIL, body)
                self.assertNotIn(FIRST_NAME, body)

    def test_a_read_only_secret_is_masked_in_an_editors_form(self):
        body = self._body(_user("boss", is_staff=True, is_superuser=True), f"{self.page}?_edit=1")
        self.assertNotIn(FIRST_NAME, body)
        self.assertIn(EMAIL, body)  # an editable secret: in its masked input
