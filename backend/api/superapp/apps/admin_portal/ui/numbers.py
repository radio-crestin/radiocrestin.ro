"""A number from a request, read strictly, in one place.

`str.isdigit()` is true for "²", "①" and other Unicode digits that `int()`
refuses, and for digit strings far too long for any column: a page that
checked `isdigit()` and then called `int()` answered such a crafted request
with an error page. Every number a page, a form, an address or a header
names, and every number the platform reads back from text, goes through
`plain_number`: ASCII digits only, at most `MOST_DIGITS` of them, else
nothing. No sign, no spaces, no "+": a page that gets nothing goes on as
without the value, or refuses in words.

`make patterns-check` keeps it so: no `.isdigit()` in the apps but on a line
that says why it is no number (`# isdigit: <reason>`, audit/patterns.py)."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Iterable

# A row's number and every whole-number column fit (2**63 has 19 digits).
MOST_DIGITS: Final = 18
_DIGITS: Final = re.compile(r"[0-9]+")


def plain_number(text: object, *, most_digits: int = MOST_DIGITS) -> int | None:
    """The number `text` names (a str, or an int Django or JSON gave), or
    None: ASCII digits only, 1 to `most_digits` of them. Never raises."""
    if isinstance(text, bool):
        return None
    value = str(text) if isinstance(text, int) else text
    if not isinstance(value, str) or len(value) > most_digits or not _DIGITS.fullmatch(value):
        return None
    return int(value)


def plain_digits(text: str) -> bool:
    """`text` is ASCII digits only, however many (a declared length, which
    may be past every number of ours: it is never made a number here)."""
    return bool(_DIGITS.fullmatch(text))


def plain_numbers(values: Iterable[object], *, most_digits: int = MOST_DIGITS) -> list[int]:
    """The numbers among `values` (a form's ticked rows, an address's list),
    in their order; the rest left out."""
    found = (plain_number(value, most_digits=most_digits) for value in values)
    return [number for number in found if number is not None]
