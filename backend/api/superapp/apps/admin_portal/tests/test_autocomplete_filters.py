"""The chained select's autocomplete view applies only the filters its field declares (autocomplete/views.py)."""

from types import SimpleNamespace

from django.core.exceptions import BadRequest
from django.test import SimpleTestCase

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
