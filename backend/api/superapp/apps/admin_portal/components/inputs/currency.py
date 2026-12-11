"""Money: an amount in one currency, or an amount and its currency.

    price = forms.DecimalField(max_digits=12, decimal_places=2, widget=CurrencyInput(currency="EUR"))
    budget = CurrencyAmountField(currencies=("EUR", "USD", "GBP"))     # cleaned: Money(Decimal("120.00"), "EUR")
    budget = CurrencyAmountField(currencies=Currency.choices)          # codes from choices too

CurrencyInput: the amount right-aligned in tabular figures, the symbol before it and the code after ("€ 24.00 EUR").
A number field (a DecimalField's step comes with it), the browser's spinners hidden.
CurrencyAmountWidget / CurrencyAmountField: the amount and a currency picked beside it in the same box. The field
cleans to Money, a named tuple: `amount, currency = form.cleaned_data["budget"]` or `.amount` / `.currency`; it
takes a Money or a plain (amount, code) tuple as its initial value.
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from typing import Any, NamedTuple

from django import forms
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.components.charts.formats import SYMBOLS

from .affix import AffixMixin
from .base import merge_class


class Money(NamedTuple):
    amount: Decimal
    currency: str


def currency_codes(currencies: Iterable[str | tuple[str, Any]]) -> tuple[str, ...]:
    """Upper-case codes from codes ("EUR") or choices (("EUR", "Euro"), a TextChoices' .choices)."""
    return tuple(str(item[0] if isinstance(item, tuple | list) else item).upper() for item in currencies)


def symbol(code: str) -> str:
    return SYMBOLS.get(code.upper(), "")


class CurrencyInput(AffixMixin, forms.NumberInput):
    align = "end"

    def __init__(self, attrs: dict[str, Any] | None = None, *, currency: str = "EUR", **kwargs: Any) -> None:
        self.currency = currency.upper()
        sign = symbol(self.currency)
        kwargs.setdefault("prefix", sign if sign and sign != self.currency else None)
        kwargs.setdefault("suffix", self.currency)
        super().__init__(merge_class({"inputmode": "decimal", **(attrs or {})}, "el-num"), **kwargs)


class CurrencyAmountWidget(forms.MultiWidget):
    """An amount and a currency in one box (the select stays native: data-no-combo). No class on the MultiWidget
    itself: its attrs override its parts' own."""

    template_name = "components/inputs/currency_amount.html"

    def __init__(
        self, attrs: dict[str, Any] | None = None, *, currencies: Iterable[str | tuple[str, Any]] = ("EUR", "USD", "GBP")
    ) -> None:
        self.currencies = currency_codes(currencies)
        amount = forms.NumberInput(attrs={"class": "el-control-input el-num", "step": "any", "inputmode": "decimal"})
        currency = forms.Select(
            attrs={"class": "el-control-select", "data-no-combo": "", "aria-label": _("Currency")},
            choices=[(code, code) for code in self.currencies],
        )
        super().__init__([amount, currency], attrs)  # posted as <name>_0 and <name>_1, as Django's own

    def decompress(self, value: Any) -> list[Any]:
        if isinstance(value, tuple | list) and len(value) == 2:  # noqa: PLR2004 - (amount, currency)
            return [value[0], str(value[1]).upper()]
        return [value, self.currencies[0]] if value not in (None, "") else [None, self.currencies[0]]


class CurrencyAmountField(forms.MultiValueField):
    widget = CurrencyAmountWidget
    default_error_messages = {"currency": _("Choose one of the listed currencies.")}

    def __init__(
        self,
        *,
        currencies: Iterable[str | tuple[str, Any]] = ("EUR", "USD", "GBP"),
        max_digits: int | None = 12,
        decimal_places: int | None = 2,
        min_value: Decimal | int | None = None,
        **kwargs: Any,
    ) -> None:
        self.currencies = currency_codes(currencies)
        fields = (
            forms.DecimalField(max_digits=max_digits, decimal_places=decimal_places, min_value=min_value),
            forms.ChoiceField(choices=[(code, code) for code in self.currencies]),
        )
        kwargs.setdefault("widget", CurrencyAmountWidget(currencies=self.currencies))
        super().__init__(fields, require_all_fields=True, **kwargs)

    def compress(self, data_list: list[Any]) -> Money | None:
        if not data_list or data_list[0] in (None, ""):
            return None
        amount, currency = data_list
        if currency not in self.currencies:
            raise ValidationError(self.error_messages["currency"], code="currency")
        return Money(amount, currency)
