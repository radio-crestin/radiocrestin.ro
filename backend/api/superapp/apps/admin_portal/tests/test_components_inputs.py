"""The form inputs (components/inputs/): each renders through its template with no inline script or style, reads
its value back from the form data, and the fields clean to what they promise."""

import datetime as dt
import re
from decimal import Decimal

from django import forms
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from django.utils import translation

from ..components.inputs import (
    AffixInput,
    AutoTextarea,
    CheckboxCards,
    CheckboxInput,
    ColorField,
    ColorInput,
    ComboSelect,
    ComboSelectMultiple,
    CurrencyAmountField,
    CurrencyAmountWidget,
    CurrencyInput,
    DateInput,
    DateRangeField,
    DateRangeWidget,
    FileDropInput,
    Money,
    OTPInput,
    PercentInput,
    RadioCards,
    SearchInput,
    SegmentedControl,
    SelectInput,
    SwitchInput,
    TagsField,
    TagsInput,
)
from ..components.inputs.date_range import months_before, preset_range, presets_for
from ..components.inputs.select import SEARCH_FROM
from ..components.inputs.tags import split_tags

TODAY = dt.date(2026, 5, 31)
CHOICES = [("a", "Alpha"), ("b", "Beta"), ("c", "Gamma")]


class EveryInputForm(forms.Form):
    website = forms.CharField(widget=AffixInput(prefix="https://", suffix=".com"), help_text="Your shop")
    q = forms.CharField(required=False, widget=SearchInput())
    price = forms.DecimalField(max_digits=8, decimal_places=2, widget=CurrencyInput(currency="EUR"))
    budget = CurrencyAmountField(required=False, currencies=("EUR", "USD"))
    rate = forms.DecimalField(widget=PercentInput())
    due = forms.DateField(widget=DateInput())
    period = DateRangeField(required=False)
    kind = forms.ChoiceField(choices=CHOICES, widget=SelectInput())
    live = forms.BooleanField(required=False, widget=SwitchInput(text="Live"))
    agree = forms.BooleanField(required=False, widget=CheckboxInput(text="I agree"))
    plan = forms.ChoiceField(choices=CHOICES, widget=RadioCards(descriptions={"a": "First"}, icons={"a": "home"}))
    picks = forms.MultipleChoiceField(required=False, choices=CHOICES, widget=CheckboxCards())
    every = forms.ChoiceField(choices=CHOICES, widget=SegmentedControl())
    tags = TagsField(required=False, suggestions=("x", "y"))
    color = ColorField(required=False)
    code = forms.CharField(min_length=6, max_length=6, widget=OTPInput(length=6))
    file = forms.FileField(required=False, widget=FileDropInput())
    note = forms.CharField(required=False, max_length=120, widget=AutoTextarea())


def render(form):
    return str(form)


class RenderTests(SimpleTestCase):
    def test_every_input_renders_without_inline_script_or_style(self):
        html = render(EveryInputForm())
        self.assertNotIn("<script", html)
        self.assertNotRegex(html, r"\son[a-z]+=")
        self.assertNotIn(" style=", html)
        self.assertNotIn("javascript:", html)
        self.assertNotRegex(html, r'\s(?:fill|stroke|color)="#')  # no colour values in the markup

    def test_each_input_has_its_class_and_template(self):
        html = render(EveryInputForm())
        for marker in ("el-control", "el-searchbox", "el-money", "el-date", "el-daterange", "el-native-select",
                       "el-toggle", "el-check", "el-choice-card", "el-seg", "el-tags", "el-color", "el-otp",
                       "el-drop", "el-autotext"):  # fmt: skip
            with self.subTest(marker):
                self.assertIn(marker, html)

    def test_affixes_describe_the_field_alongside_the_help_text(self):
        html = str(EveryInputForm()["website"])
        self.assertIn('id="id_website_prefix"', html)
        described = re.search(r'aria-describedby="([^"]*)"', html).group(1).split()
        self.assertEqual(described, ["id_website_helptext", "id_website_prefix", "id_website_suffix"])

    def test_currency_input(self):
        html = str(EveryInputForm(initial={"price": Decimal("24.5")})["price"])
        self.assertIn('type="number"', html)
        self.assertIn('step="0.01"', html)  # DecimalField's step comes with the number field
        self.assertIn("el-num", html)
        self.assertIn(">€<", html)
        self.assertIn(">EUR<", html)
        self.assertIn("is-end", html)

    def test_select_stays_native_and_the_amounts_currency_too(self):
        form = EveryInputForm()
        self.assertIn("data-no-combo", str(form["kind"]))
        self.assertIn("data-no-combo", str(form["budget"]))

    def test_a_long_select_turns_searchable(self):
        many = [(str(n), f"Customer {n}") for n in range(SEARCH_FROM)]
        long_list = SelectInput(choices=many).render("customer", "3")
        self.assertNotIn("data-no-combo", long_list)
        self.assertIn('class="el-select"', long_list)
        self.assertIn("data-no-combo", SelectInput(choices=many, search=False).render("customer", "3"))
        self.assertNotIn("data-no-combo", SelectInput(choices=CHOICES, search=True).render("kind", "a"))
        self.assertNotIn("data-no-combo", ComboSelect(choices=CHOICES).render("kind", "a"))
        self.assertIn("multiple", ComboSelectMultiple(choices=CHOICES).render("kinds", ["a"]))

    def test_every_widget_works_without_arguments(self):
        widgets = (AffixInput, SearchInput, CurrencyInput, CurrencyAmountWidget, PercentInput, DateInput,
                   DateRangeWidget, SelectInput, SwitchInput, CheckboxInput, RadioCards, CheckboxCards,
                   SegmentedControl, TagsInput, ColorInput, OTPInput, FileDropInput, AutoTextarea, ComboSelect)  # fmt: skip
        for widget in widgets:
            with self.subTest(widget=widget.__name__):
                made = widget()
                if hasattr(made, "choices"):
                    made.choices = CHOICES  # what a ChoiceField gives its widget
                self.assertIn('name="field', made.render("field", None, attrs={"id": "id_field"}))
        for field in (CurrencyAmountField(), DateRangeField(), TagsField(), ColorField()):
            with self.subTest(field=type(field).__name__):
                self.assertIn('name="field', field.widget.render("field", None))

    def test_search_input(self):
        html = str(EveryInputForm()["q"])
        self.assertIn('type="search"', html)
        self.assertIn('data-shortcut="/"', html)
        self.assertIn('placeholder="Search"', html)
        self.assertNotIn("data-shortcut", str(SearchInput(shortcut="").render("q", "")))

    def test_switch_and_checkbox(self):
        form = EveryInputForm(initial={"live": True})
        self.assertIn('role="switch"', str(form["live"]))
        self.assertIn("checked", str(form["live"]))
        self.assertIn('<label class="el-check-row">', str(form["agree"]))

    def test_choice_cards_carry_descriptions_and_icons(self):
        html = str(EveryInputForm()["plan"])
        self.assertEqual(html.count('type="radio"'), 3)
        self.assertIn('id="id_plan_0_desc"', html)
        self.assertIn('aria-describedby="id_plan_0_desc"', html)
        self.assertIn("el-choice-ic", html)
        self.assertEqual(str(EveryInputForm()["picks"]).count('type="checkbox"'), 3)

    def test_model_style_keys_match_by_text_too(self):
        widget = RadioCards(choices=[(1, "One")], descriptions={"1": "By text"})
        self.assertIn("By text", widget.render("n", None))

    def test_segmented_control(self):
        html = str(EveryInputForm(initial={"every": "b"})["every"])
        self.assertIn('class="el-seg"', html)
        self.assertEqual(html.count("el-seg-opt"), 3)
        self.assertRegex(html, r'value="b"[^>]*checked')

    def test_tags_render_their_chips_data_and_suggestions(self):
        html = TagsInput(suggestions=("vip",)).render("tags", ["urgent", 'a"b'], {"id": "id_tags"})
        self.assertIn('value="urgent, a&quot;b"', html)
        self.assertIn("data-tags=", html)
        self.assertIn('<datalist id="id_tags_suggestions"><option value="vip"></option></datalist>', html)

    def test_colour_swatches_and_current(self):
        html = ColorInput().render("c", "#0072e9", {"id": "id_c"})
        self.assertIn('data-color="#0072E9" aria-pressed="true"', html)
        self.assertIn('value="#0072e9"', html)  # the native picker
        self.assertIn('maxlength="7"', html)

    def test_one_time_code_boxes(self):
        html = OTPInput(length=6).render("code", "48", {"id": "id_code"})
        self.assertEqual(html.count('class="el-otp-box"'), 6)
        self.assertIn('autocomplete="one-time-code"', html)
        self.assertIn('pattern="[0-9]{6}"', html)
        self.assertEqual(OTPInput(length=4, numeric=False).render("c", "").count('class="el-otp-box"'), 4)
        self.assertNotIn("pattern", OTPInput(numeric=False).render("c", ""))

    def test_file_drop_keeps_clearable_semantics(self):
        class Stored:
            url = "/media/contract.pdf"

            def __str__(self):
                return "contract.pdf"

        html = FileDropInput().render("file", Stored(), {"id": "id_file"})
        self.assertIn('href="/media/contract.pdf"', html)
        self.assertIn('name="file-clear"', html)
        self.assertIn('type="file"', html)
        self.assertIn("multiple", FileDropInput(attrs={"multiple": True}).render("f", None))

    def test_textarea_counts_against_the_fields_maximum(self):
        html = str(EveryInputForm(initial={"note": "hello"})["note"])
        self.assertIn('maxlength="120"', html)
        self.assertIn("5 / 120", html)
        self.assertIn("id_note_count", re.search(r'aria-describedby="([^"]*)"', html).group(1))

    def test_errors_mark_the_inputs(self):
        form = EveryInputForm({"code": "12"})
        form.is_valid()
        self.assertIn('aria-invalid="true"', str(form["code"]))
        self.assertIn('aria-invalid="true"', str(form["price"]))


class DataTests(SimpleTestCase):
    def test_multi_widgets_read_their_parts(self):
        data = {"budget_0": "12.50", "budget_1": "USD", "period_0": "2026-01-01", "period_1": "2026-01-31"}
        self.assertEqual(CurrencyAmountWidget().value_from_datadict(data, {}, "budget"), ["12.50", "USD"])
        self.assertEqual(DateRangeWidget().value_from_datadict(data, {}, "period"), ["2026-01-01", "2026-01-31"])

    def test_decompress(self):
        self.assertEqual(CurrencyAmountWidget().decompress(Money(Decimal("3"), "usd")), [Decimal("3"), "USD"])
        self.assertEqual(CurrencyAmountWidget(currencies=("GBP",)).decompress(None), [None, "GBP"])
        self.assertEqual(DateRangeWidget().decompress((TODAY, TODAY)), [TODAY, TODAY])
        self.assertEqual(DateRangeWidget().decompress(None), [None, None])

    def test_file_drop_takes_one_file_or_several(self):
        upload = SimpleUploadedFile("a.txt", b"x")
        self.assertEqual(FileDropInput().value_from_datadict({}, {"f": upload}, "f"), upload)
        self.assertFalse(FileDropInput().allow_multiple_selected)
        self.assertTrue(FileDropInput(attrs={"multiple": True}).allow_multiple_selected)


class FieldTests(SimpleTestCase):
    def test_currency_amount_cleans_to_money(self):
        field = CurrencyAmountField(currencies=("EUR", "USD"))
        money = field.clean(["12.5", "USD"])
        self.assertEqual(money, Money(Decimal("12.5"), "USD"))
        self.assertEqual(money, (Decimal("12.5"), "USD"))
        amount, currency = money
        self.assertEqual((amount, currency), (Decimal("12.5"), "USD"))
        with self.assertRaises(forms.ValidationError):
            field.clean(["12.5", "JPY"])
        with self.assertRaises(forms.ValidationError):
            field.clean(["abc", "EUR"])
        self.assertIsNone(CurrencyAmountField(required=False).clean(["", "EUR"]))
        from_choices = CurrencyAmountField(currencies=[("EUR", "Euro"), ("USD", "US dollar")])
        self.assertEqual(from_choices.currencies, ("EUR", "USD"))
        self.assertEqual(from_choices.clean(["3", "USD"]), (Decimal("3"), "USD"))

    def test_date_range_cleans_to_a_pair(self):
        field = DateRangeField(required=False)
        self.assertEqual(field.clean(["2026-01-01", "2026-01-31"]), (dt.date(2026, 1, 1), dt.date(2026, 1, 31)))
        self.assertIsNone(field.clean(["", ""]))
        with self.assertRaisesMessage(forms.ValidationError, "before"):
            field.clean(["2026-02-01", "2026-01-31"])
        with self.assertRaisesMessage(forms.ValidationError, "both"):
            field.clean(["2026-02-01", ""])
        with self.assertRaises(forms.ValidationError):
            DateRangeField().clean(["", ""])

    def test_tags(self):
        self.assertEqual(split_tags(" urgent, vip,,urgent , "), ["urgent", "vip"])
        field = TagsField(max_tags=2, tag_max_length=5)
        self.assertEqual(field.clean("a, b"), ["a", "b"])
        with self.assertRaises(forms.ValidationError):
            field.clean("a, b, c")
        with self.assertRaises(forms.ValidationError):
            field.clean("toolongtag")
        with self.assertRaises(forms.ValidationError):
            field.clean("")
        self.assertEqual(TagsField(required=False).clean(""), [])
        self.assertEqual(field.prepare_value(["a", "b"]), "a, b")
        self.assertFalse(field.has_changed(["a", "b"], "a,b"))

    def test_colour(self):
        field = ColorField()
        self.assertEqual(field.clean("#0072e9"), "#0072E9")
        self.assertEqual(field.clean("0072e9"), "#0072E9")
        for bad in ("#12", "#GGGGGG", "blue"):
            with self.subTest(bad), self.assertRaises(forms.ValidationError):
                field.clean(bad)
        self.assertEqual(ColorField(required=False).clean(""), "")

    def test_presets(self):
        self.assertEqual(preset_range("today", TODAY), (TODAY, TODAY))
        self.assertEqual(preset_range("last_7_days", TODAY), (dt.date(2026, 5, 25), TODAY))
        self.assertEqual(preset_range("last_4_weeks", TODAY), (dt.date(2026, 5, 4), TODAY))
        self.assertEqual(preset_range("last_3_months", TODAY), (dt.date(2026, 3, 1), TODAY))
        self.assertEqual(preset_range("month_to_date", TODAY), (dt.date(2026, 5, 1), TODAY))
        self.assertEqual(preset_range("year_to_date", TODAY), (dt.date(2026, 1, 1), TODAY))
        self.assertEqual(preset_range("all_time", TODAY), (None, None))
        self.assertEqual(months_before(dt.date(2026, 5, 31), 3), dt.date(2026, 2, 28))
        self.assertEqual(months_before(dt.date(2026, 1, 15), 2), dt.date(2025, 11, 15))
        with translation.override("en"):
            presets = presets_for(("today", "all_time", "nope"), today=TODAY)
        self.assertEqual([p.key for p in presets], ["today", "all_time"])
        self.assertEqual((presets[0].start_iso, presets[1].end_iso), ("2026-05-31", ""))

    def test_presets_are_written_on_the_menu(self):
        html = DateRangeWidget(presets=("today",)).render("p", None, {"id": "id_p"})
        self.assertIn('data-key="today"', html)
        self.assertNotIn("last_7_days", html)
        self.assertNotIn("el-daterange-menu", DateRangeWidget(presets=False).render("p", None))

    def test_the_whole_form_validates(self):
        upload = SimpleUploadedFile("c.pdf", b"%PDF")
        data = {
            "website": "acme", "price": "24.50", "budget_0": "100", "budget_1": "USD", "rate": "12.5",
            "due": "2026-01-31", "period_0": "2026-01-01", "period_1": "2026-01-31", "kind": "b",
            "live": "on", "plan": "a", "picks": ["a", "c"], "every": "c", "tags": "x, y", "color": "#314ef4",
            "code": "123456", "note": "Hi",
        }  # fmt: skip
        from django.utils.datastructures import MultiValueDict  # noqa: PLC0415

        form = EveryInputForm(MultiValueDict({k: v if isinstance(v, list) else [v] for k, v in data.items()}), {"file": upload})
        self.assertTrue(form.is_valid(), form.errors)
        cleaned = form.cleaned_data
        self.assertEqual(cleaned["budget"], Money(Decimal("100"), "USD"))
        self.assertEqual(cleaned["period"], (dt.date(2026, 1, 1), dt.date(2026, 1, 31)))
        self.assertEqual(cleaned["tags"], ["x", "y"])
        self.assertEqual(cleaned["color"], "#314EF4")
        self.assertEqual(cleaned["picks"], ["a", "c"])
        self.assertTrue(cleaned["live"])
