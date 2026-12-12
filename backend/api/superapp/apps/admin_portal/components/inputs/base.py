"""What the inputs share: their classes merged into the widget's attrs, a value that fills the template's own
context, and descriptions added to aria-describedby without losing Django's (help text).

Every input renders through its template in themes/base/templates/components/inputs/ (the project's form renderer finds
them), carries its look in classes (themes/base/css/components/inputs.css) and its behaviour, if any, in an Alpine
component registered by the theme's script: no inline script or style, so it works under the strict CSP and in fragments
htmx swaps in (edit cards, the add dialog).
"""

from __future__ import annotations

from typing import Any


def merge_class(attrs: dict[str, Any] | None, *classes: str) -> dict[str, Any]:
    """`attrs` with `classes` added in front of any class it already has."""
    merged = {**(attrs or {})}
    merged["class"] = " ".join(filter(None, [*classes, merged.get("class", "")]))
    return merged


def described_by(attrs: dict[str, Any], *ids: str) -> None:
    """Add `ids` to the widget's aria-describedby (Django puts the help text's id there)."""
    present = [part for part in str(attrs.get("aria-describedby", "")).split() if part]
    joined = " ".join(dict.fromkeys([*present, *filter(None, ids)]))
    if joined:
        attrs["aria-describedby"] = joined


class ThemedWidget:
    """A widget of the theme: `css_class` on its control, its template, and `extra_context()` for the template."""

    css_class: str = "el-input"

    def __init__(self, attrs: dict[str, Any] | None = None, *args: Any, **kwargs: Any) -> None:
        super().__init__(merge_class(attrs, self.css_class), *args, **kwargs)  # type: ignore[call-arg]

    def extra_context(self, name: str, value: Any, attrs: dict[str, Any]) -> dict[str, Any]:  # noqa: ARG002
        return {}

    def get_context(self, name: str, value: Any, attrs: dict[str, Any] | None) -> dict[str, Any]:
        context: dict[str, Any] = super().get_context(name, value, attrs)  # type: ignore[misc]
        context["widget"].update(self.extra_context(name, value, context["widget"]["attrs"]))
        return context
