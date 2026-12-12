"""How a chart writes its values: in full for tooltips and metric values, short for axis labels.

    Format.currency("EUR")      €1,240.00    €1.2K     (the symbol before or after the amount, as the language writes it)
    Format.number()             1,240        1.2K
    Format.percent()            12.5%        12.5%     (the value in percent; fraction=True when 0.125 means 12.5 %)
    Format.compact()            1.2K         1.2K

Grouping and the decimal separator follow the active language (django.utils.formats), so German reads "1.240,00 €";
no Babel. A missing value (None) reads "—".
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Final, Literal

from django.utils import formats, translation

type Number = int | float | Decimal

MINUS: Final = "−"
NBSP: Final = " "
MISSING: Final = "—"
SYMBOLS: Final = {
    "EUR": "€", "USD": "$", "GBP": "£", "JPY": "¥", "CNY": "CN¥", "INR": "₹", "KRW": "₩", "BRL": "R$",
    "CAD": "CA$", "AUD": "A$", "NZD": "NZ$", "MXN": "MX$", "HKD": "HK$", "SGD": "S$", "CHF": "CHF",
    "SEK": "kr", "NOK": "kr", "DKK": "kr", "PLN": "zł", "CZK": "Kč", "HUF": "Ft", "RON": "lei", "TRY": "₺",
}  # fmt: skip
# Currencies without minor units.
NO_CENTS: Final = frozenset({"JPY", "KRW", "VND", "CLP", "ISK", "UGX"})
# Languages that write the currency symbol after the amount, with a space ("1.240,00 €") and "12,5 %".
AFTER: Final = frozenset({
    "de", "fr", "es", "it", "nl", "pl", "ro", "pt", "sv", "da", "fi", "nb", "no", "cs", "sk", "hu", "bg", "hr",
    "sl", "lt", "lv", "et", "el", "ru", "uk", "tr",
})  # fmt: skip
UNITS: Final = ((10**12, "T"), (10**9, "B"), (10**6, "M"), (10**3, "K"))

Kind = Literal["number", "currency", "percent", "compact"]


def _decimal(value: Number) -> Decimal:
    try:
        return value if isinstance(value, Decimal) else Decimal(str(value))
    except InvalidOperation:
        return Decimal(0)


def _symbol_after() -> bool:
    return (translation.get_language() or "en").split("-")[0] in AFTER


def grouped(value: Number, decimals: int) -> str:
    """`value` rounded half up to `decimals` places, with the language's grouping and separator, without a sign."""
    exact = abs(_decimal(value)).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    return formats.number_format(exact, decimal_pos=decimals, use_l10n=True, force_grouping=True)


def places(value: Number, most: int = 2) -> int:
    """The decimals `value` needs, at most `most` (2.5 needs 1, 2.0 none)."""
    exact = abs(_decimal(value))
    for decimals in range(most + 1):
        if exact == exact.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP):
            return decimals
    return most


def compact(value: Number) -> str:
    """1.5K, 12.4M, 950: one decimal at most, none when it is .0; without a sign."""
    size = abs(float(value))
    for index, (limit, suffix) in enumerate(UNITS):
        if size < limit:
            continue
        scaled = round(size / limit, 1)
        if scaled >= 1000 and index > 0:  # 999,960 is 1M, not 1000K
            limit, suffix = UNITS[index - 1]
            scaled = round(size / limit, 1)
        return grouped(scaled, places(scaled, 1)) + suffix
    return grouped(size, places(size, 2 if size < 10 else 1 if size < 100 else 0))


def signed(text: str, value: Number | None) -> str:
    return f"{MINUS}{text}" if value is not None and float(value) < 0 else text


@dataclass(frozen=True)
class Format:
    """A value format; `fmt(value)` writes it in full, `fmt.short(value)` for an axis."""

    kind: Kind = "number"
    code: str = ""  # the currency's ISO code
    decimals: int | None = None  # None: the kind's own (2 for most currencies, 0 for numbers, 1 for percent)
    fraction: bool = False  # percent: 0.125 means 12.5 %
    show_code: bool = False  # currency: "€24.00 EUR", for lists where currencies mix

    @classmethod
    def currency(cls, code: str = "EUR", decimals: int | None = None, *, show_code: bool = False) -> Format:
        return cls("currency", code.upper(), decimals, show_code=show_code)

    @classmethod
    def number(cls, decimals: int = 0) -> Format:
        return cls("number", decimals=decimals)

    @classmethod
    def percent(cls, decimals: int = 1, *, fraction: bool = False) -> Format:
        return cls("percent", decimals=decimals, fraction=fraction)

    @classmethod
    def compact(cls) -> Format:
        return cls("compact")

    def __call__(self, value: Number | None) -> str:
        return self.format(value)

    def format(self, value: Number | None) -> str:
        if value is None:
            return MISSING
        if self.kind == "currency":
            return signed(self._money(grouped(value, self._cents())), value)
        if self.kind == "percent":
            return signed(self._percent(grouped(self._percent_value(value), self._places(1))), value)
        if self.kind == "compact":
            return signed(compact(value), value)
        return signed(grouped(value, self._places(0)), value)

    def short(self, value: Number | None) -> str:
        """For an axis or a tight cell: thousands and up as 1.5K."""
        if value is None:
            return MISSING
        if self.kind == "currency":
            big = abs(float(value)) >= 1000
            text = compact(value) if big else grouped(value, places(value, self._cents()))
            return signed(self._money(text, code=False), value)
        if self.kind == "percent":
            scaled = self._percent_value(value)
            return signed(self._percent(grouped(scaled, places(scaled, self._places(1)))), value)
        if abs(float(value)) >= 1000 or self.kind == "compact":
            return signed(compact(value), value)
        return signed(grouped(value, places(value, 2)), value)

    def _places(self, default: int) -> int:
        return default if self.decimals is None else self.decimals

    def _cents(self) -> int:
        return self._places(0 if self.code in NO_CENTS else 2)

    def _percent_value(self, value: Number) -> Number:
        return _decimal(value) * 100 if self.fraction else value

    def _money(self, amount: str, *, code: bool = True) -> str:
        symbol = SYMBOLS.get(self.code, self.code)
        if _symbol_after():
            text = f"{amount}{NBSP}{symbol}"
        else:  # "CHF 24.00", "€24.00"
            text = f"{symbol}{NBSP}{amount}" if symbol.isalpha() else f"{symbol}{amount}"
        if code and self.show_code and symbol != self.code:
            text = f"{text} {self.code}"
        return text

    def _percent(self, amount: str) -> str:
        return f"{amount}{NBSP}%" if _symbol_after() else f"{amount}%"


def is_number(value: object) -> bool:
    if isinstance(value, bool) or value is None:
        return False
    if isinstance(value, int):
        return True
    if isinstance(value, Decimal):
        return value.is_finite()
    return isinstance(value, float) and math.isfinite(value)
