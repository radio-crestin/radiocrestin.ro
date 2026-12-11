"""The date range control (components/inputs/date_range_picker.py): its periods worked out for today, reading a range
from a query string, the form field, and what the chip says."""

import datetime as dt

from django import forms
from django.template.loader import render_to_string
from django.test import SimpleTestCase, override_settings
from django.utils import translation

from ..components.inputs import DateRangePickerField, DateRangePickerWidget, date_range_picker, read_range
from ..components.inputs.date_range_picker import periods, range_label

TODAY = dt.date(2026, 12, 11)


class PeriodTests(SimpleTestCase):
    def _ranges(self, *keys):
        return {p.key: (p.start, p.end) for p in periods(keys, TODAY)}

    def test_each_period_ends_today_or_is_a_whole_month(self):
        found = self._ranges("today", "last_7_days", "last_4_weeks", "last_6_months", "month_to_date",
                             "quarter_to_date", "year_to_date", "last_month", "all_time")  # fmt: skip
        self.assertEqual(found["today"], (TODAY, TODAY))
        self.assertEqual(found["last_7_days"], (dt.date(2026, 12, 5), TODAY))
        self.assertEqual(found["last_4_weeks"], (dt.date(2026, 11, 14), TODAY))
        self.assertEqual(found["last_6_months"], (dt.date(2026, 6, 12), TODAY))
        self.assertEqual(found["month_to_date"], (dt.date(2026, 12, 1), TODAY))
        self.assertEqual(found["quarter_to_date"], (dt.date(2026, 10, 1), TODAY))
        self.assertEqual(found["year_to_date"], (dt.date(2026, 1, 1), TODAY))
        self.assertEqual(found["last_month"], (dt.date(2026, 11, 1), dt.date(2026, 11, 30)))
        self.assertEqual(found["all_time"], (None, None))

    def test_a_period_can_be_renamed_and_unknown_keys_are_left_out(self):
        found = periods([("month_to_date", "Current month"), "no_such_period"], TODAY)
        self.assertEqual([(p.key, p.label) for p in found], [("month_to_date", "Current month")])


class ReadRangeTests(SimpleTestCase):
    def test_iso_dates_are_read_and_anything_else_is_none(self):
        self.assertEqual(read_range({"a": "2026-12-01", "b": "2026-12-08"}, "a", "b"), (dt.date(2026, 12, 1), dt.date(2026, 12, 8)))
        self.assertEqual(read_range({"a": "yesterday", "b": "2026-13-40"}, "a", "b"), (None, None))
        self.assertEqual(read_range({}, "a", "b"), (None, None))

    def test_a_reversed_pair_is_put_the_right_way_round(self):
        self.assertEqual(read_range({"a": "2026-12-08", "b": "2026-12-01"}, "a", "b"), (dt.date(2026, 12, 1), dt.date(2026, 12, 8)))


class Form(forms.Form):
    period = DateRangePickerField(required=False, names=("after", "before"), presets=("last_7_days",))


@override_settings(FORMAT_MODULE_PATH="superapp.apps.admin_portal.ui.formats")
class FieldTests(SimpleTestCase):
    def test_it_posts_two_named_fields_and_cleans_to_a_pair(self):
        form = Form({"period_after": "2026-12-01", "period_before": "2026-12-08"})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["period"], (dt.date(2026, 12, 1), dt.date(2026, 12, 8)))
        empty = Form({})
        self.assertTrue(empty.is_valid())
        self.assertIsNone(empty.cleaned_data["period"])
        self.assertFalse(Form({"period_after": "2026-12-08", "period_before": "2026-12-01"}).is_valid())

    def test_it_renders_the_chip_the_popover_and_hidden_fields(self):
        html = str(Form({"period_after": "2026-12-01", "period_before": "2026-12-08"})["period"])
        self.assertIn('x-data="elDateRangePicker"', html)
        self.assertIn('type="hidden" name="period_after" value="2026-12-01"', html)
        self.assertIn('type="hidden" name="period_before" value="2026-12-08"', html)
        self.assertIn('class="el-drp-chip"', html)
        self.assertIn('data-key="last_7_days"', html)
        self.assertIn("<noscript>", html)  # two plain date fields without JavaScript
        self.assertIn('name="field_0"', DateRangePickerWidget().render("field", None))


@override_settings(FORMAT_MODULE_PATH="superapp.apps.admin_portal.ui.formats")
class ChipTests(SimpleTestCase):
    def test_the_chip_names_the_period_else_the_dates_else_all_time(self):
        with translation.override("en"):
            week = date_range_picker("a", "b", dt.date(2026, 12, 5), TODAY, today=TODAY)
            self.assertEqual(week.value_label, "Last 7 days")
            custom = date_range_picker("a", "b", dt.date(2026, 12, 1), dt.date(2026, 12, 8), today=TODAY)
            self.assertEqual(custom.value_label, "1 Dec → 8 Dec")  # the year only when it isn't this one
            last_year = date_range_picker("a", "b", dt.date(2025, 12, 1), dt.date(2026, 1, 8), today=TODAY)
            self.assertEqual(last_year.value_label, "1 Dec 2025 → 8 Jan")
            self.assertEqual(date_range_picker("a", "b", today=TODAY).value_label, "All time")
            self.assertEqual(range_label(dt.date(2026, 12, 1), None, TODAY), "From 1 Dec")
            self.assertEqual((custom.date_format, custom.date_format_this_year), ("j M Y", "j M"))
        with translation.override("de"):
            self.assertEqual(range_label(TODAY, TODAY, TODAY), "11.12.")

    def test_inline_has_no_chip_and_future_days_are_capped_unless_allowed(self):
        inline = render_to_string("components/inputs/date_range_picker.html", {"picker": date_range_picker(inline=True, months=1, today=TODAY)})
        self.assertNotIn("el-drp-chip", inline)
        self.assertIn("data-inline", inline)
        self.assertIn('data-months="1"', inline)
        self.assertIn('data-max="2026-12-11"', inline)
        self.assertEqual(date_range_picker(allow_future=True, today=TODAY).max_iso, "")
        submit = render_to_string("components/inputs/date_range_picker.html", {"picker": date_range_picker(submit=True)})
        self.assertIn("data-submit", submit)
