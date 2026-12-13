"""A percentage: a number right-aligned with "%" after it. The value is the number typed (12.5 for 12.5 %).

    discount = forms.DecimalField(max_digits=5, decimal_places=2, min_value=0, max_value=100, widget=PercentInput())
"""

from __future__ import annotations

from typing import Any

from django import forms

from .affix import AffixMixin
from .base import merge_class


class PercentInput(AffixMixin, forms.NumberInput):
    align = "end"

    def __init__(self, attrs: dict[str, Any] | None = None, **kwargs: Any) -> None:
        kwargs.setdefault("suffix", "%")
        super().__init__(merge_class({"inputmode": "decimal", **(attrs or {})}, "el-num"), **kwargs)
