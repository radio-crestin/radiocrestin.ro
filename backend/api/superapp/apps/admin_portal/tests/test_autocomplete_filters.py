"""The chained select's autocomplete view applies only the filters its field declares (autocomplete/views.py). It is
the admin's own autocomplete (sites.py), so like every admin page only signed-in staff reach it."""

from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import BadRequest
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from ..autocomplete.views import declared_filters

FIELD = SimpleNamespace(filters={"is_visible": True}, dynamic_filters={"region": "region"})


class DeclaredFiltersTests(SimpleTestCase):
    def test_the_static_filters_keep_the_fields_values(self):
        self.assertEqual(declared_filters(FIELD, '{"is_visible": false}'), {"is_visible": True})

    def test_a_declared_dynamic_filter_takes_the_sent_value(self):
        self.assertEqual(declared_filters(FIELD, '{"region": 7}'), {"is_visible": True, "region": 7})

    def test_an_empty_dynamic_value_is_left_out(self):
        self.assertEqual(declared_filters(FIELD, '{"region": ""}'), {"is_visible": True})

    def test_an_undeclared_lookup_is_refused(self):
        for sent in ('{"owner__password__startswith": "a"}', '{"region__owner__email": "x"}'):
            with self.subTest(sent), self.assertRaises(BadRequest):
                declared_filters(FIELD, sent)

    def test_only_plain_values(self):
        with self.assertRaises(BadRequest):
            declared_filters(FIELD, '{"region": {"__in": [1]}}')

    def test_bad_json_is_refused(self):
        for sent in ("{", "[1]"):
            with self.subTest(sent), self.assertRaises(BadRequest):
                declared_filters(FIELD, sent)

    def test_a_field_without_filters_takes_none(self):
        self.assertEqual(declared_filters(SimpleNamespace(), ""), {})
        with self.assertRaises(BadRequest):
            declared_filters(SimpleNamespace(), '{"pk": 1}')


class AutocompleteGateTests(TestCase):
    """The audit outbox's event field: its choices are the audit trail's events."""

    def setUp(self):
        self.url = reverse("admin:autocomplete") + "?app_label=admin_portal&model_name=auditoutbox&field_name=event"

    def _person(self, name, **flags):
        user_model = get_user_model()
        value = f"{name}@example.com" if "email" in user_model.USERNAME_FIELD else name
        user = user_model.objects.create(**{user_model.USERNAME_FIELD: value, **flags})
        view = Permission.objects.get(content_type__app_label="admin_portal", codename="view_auditevent")
        user.user_permissions.add(view)
        return user

    def test_someone_not_signed_in_goes_to_the_sign_in_page(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("admin:login")))

    def test_someone_without_staff_access_does_too(self):
        self.client.force_login(self._person("member"))
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("admin:login")))

    def test_staff_get_the_choices_never_cached_with_the_declared_filters_only(self):
        self.client.force_login(self._person("clerk", is_staff=True))
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(self.client.get(self.url + '&filters={"pk": 1}').status_code, 400)
