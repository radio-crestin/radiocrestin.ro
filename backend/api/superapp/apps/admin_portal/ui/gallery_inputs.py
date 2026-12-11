"""The gallery's inputs (themes/base/templates/ui/gallery/sections/inputs.html): every input of components/inputs/ in
one real Django form. It opens bound to sample values with a few mistakes, so each error state shows; "Check" posts it
back and shows what each field cleaned to. Nothing is stored."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from django import forms
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.components.inputs import (
    AffixInput,
    AutoTextarea,
    CheckboxCards,
    CheckboxInput,
    ColorField,
    CurrencyAmountField,
    CurrencyInput,
    DateInput,
    DateRangeField,
    DateRangePickerField,
    FileDropInput,
    OTPInput,
    PercentInput,
    RadioCards,
    SearchInput,
    SegmentedControl,
    SelectInput,
    SwitchInput,
    TagsField,
)

if TYPE_CHECKING:
    from django.http import HttpRequest

PREFIX = "in"
WIDE = frozenset({"period", "report", "plan", "channels", "contract", "note", "accent"})  # fields that take the form's whole row
PLANS = [("starter", _("Starter")), ("growth", _("Growth")), ("scale", _("Scale"))]
CHANNELS = [("email", _("Email")), ("sms", _("Text message")), ("push", _("Push notification"))]


class SampleInputsForm(forms.Form):
    website = forms.CharField(label=_("Website"), widget=AffixInput(prefix="https://"), help_text=_("Without https://."))
    reference = forms.CharField(label=_("Reference"), required=False, widget=AffixInput(icon="tag"))
    search = forms.CharField(label=_("Search"), required=False, widget=SearchInput(attrs={"placeholder": _("Search customers")}))
    price = forms.DecimalField(label=_("Price"), max_digits=10, decimal_places=2, min_value=0, widget=CurrencyInput(currency="EUR"))
    budget = CurrencyAmountField(label=_("Monthly budget"), currencies=("EUR", "USD", "GBP"))
    discount = forms.DecimalField(label=_("Discount"), max_digits=5, decimal_places=1, min_value=0, max_value=100, widget=PercentInput())
    due = forms.DateField(label=_("Due date"), widget=DateInput())
    period = DateRangeField(label=_("Period"), required=False)
    report = DateRangePickerField(label=_("Report period"), required=False, presets=("today", "last_7_days", "last_4_weeks", "month_to_date", "all_time"))
    country = forms.ChoiceField(
        label=_("Country"), widget=SelectInput(),
        choices=[("", _("Choose a country")), ("de", _("Germany")), ("fr", _("France")), ("nl", _("Netherlands"))],
    )  # fmt: skip
    auto_payouts = forms.BooleanField(label=_("Automatic payouts"), required=False, widget=SwitchInput(text=_("Pay out the balance every day")))
    receipt = forms.BooleanField(label=_("Receipt"), required=False, widget=CheckboxInput(text=_("Email the customer a receipt")))
    plan = forms.ChoiceField(
        label=_("Plan"), choices=PLANS,
        widget=RadioCards(
            descriptions={"starter": _("Up to 3 sites, email support"), "growth": _("Up to 20 sites, reports"),
                          "scale": _("Unlimited sites, priority support")},
            icons={"starter": "home", "growth": "chart", "scale": "rocket"},
        ),
    )  # fmt: skip
    channels = forms.MultipleChoiceField(
        label=_("Notify by"), choices=CHANNELS,
        widget=CheckboxCards(descriptions={"email": _("To the account's address"), "sms": _("To the phone on file"),
                                           "push": _("In the mobile app")}),
    )  # fmt: skip
    interval = forms.ChoiceField(
        label=_("Interval"), widget=SegmentedControl(),
        choices=[("day", _("Daily")), ("week", _("Weekly")), ("month", _("Monthly"))],
    )  # fmt: skip
    labels = TagsField(label=_("Labels"), required=False, suggestions=("urgent", "finance", "export", "vip"), max_tags=5)
    accent = ColorField(label=_("Brand colour"), required=False)
    code = forms.CharField(label=_("Verification code"), min_length=6, max_length=6, widget=OTPInput(length=6))
    contract = forms.FileField(label=_("Contract"), required=False, widget=FileDropInput(), help_text=_("PDF, at most 5 MB."))
    note = forms.CharField(label=_("Note"), required=False, max_length=200, widget=AutoTextarea())


class Bound(dict):
    """A dict that answers getlist() like a QueryDict (CheckboxSelectMultiple reads it)."""

    def getlist(self, key: str, default: Any = None) -> list[Any]:
        value = self.get(key, default if default is not None else [])
        return value if isinstance(value, list) else [value]


def sample_data() -> Bound:
    """Sample values with three mistakes (no website, a colour without six digits, a short code)."""
    today = timezone.localdate()
    values: dict[str, Any] = {
        "website": "",
        "reference": "PO-2026-118",
        "price": Decimal("49.00"),
        "budget_0": "1200",
        "budget_1": "EUR",
        "discount": "12.5",
        "due": (today + dt.timedelta(days=14)).isoformat(),
        "period_0": (today - dt.timedelta(days=6)).isoformat(),
        "period_1": today.isoformat(),
        "report_0": (today - dt.timedelta(days=6)).isoformat(),
        "report_1": today.isoformat(),
        "country": "de",
        "auto_payouts": "on",
        "plan": "growth",
        "channels": ["email", "push"],
        "interval": "week",
        "labels": "urgent, vip",
        "accent": "#533AF",
        "code": "4821",
        "note": "Call before delivering: the gate code changed in May.",
    }
    return Bound({f"{PREFIX}-{key}": value for key, value in values.items()})


def inputs_form(request: HttpRequest) -> tuple[SampleInputsForm, dict[str, Any] | None]:
    """The form, posted back or bound to the sample, and what it cleaned to when it is valid."""
    if request.method == "POST" and "_inputs" in request.POST:
        form = SampleInputsForm(request.POST, request.FILES, prefix=PREFIX)
    else:
        form = SampleInputsForm(sample_data(), prefix=PREFIX)
    cleaned = None
    if form.is_valid():
        cleaned = {form[name].label: repr(value) for name, value in form.cleaned_data.items()}
    return form, cleaned
