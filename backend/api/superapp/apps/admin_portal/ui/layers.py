"""Layers over every page: what an app puts on top of the
portal's pages (the help app's docked guide), registered from its `ready`
and drawn by the page skeleton, so the theme loads no app's tags or URLs.

    layers.register("ui-guide-layer", render=guide_html, close="admin:help_close",
                    html_class=lambda request: "el-gd-docked" if docked(request) else "")

`render(request)` returns the layer's HTML (safe, e.g. render_to_string) or
""; `close` is the URL name the layer's script posts to when it is closed;
`html_class(request)` adds classes to <html> from the first paint (the page
makes room for a docked layer before any script runs). Without a
registration there is no layer. A held account (shell.held: it may open only
its own account pages for now) gets none: a layer is an app's content over
whatever page is open, the account's own pages too.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

    from django.http import HttpRequest


@dataclass(frozen=True)
class Layer:
    id: str
    render: Callable[[HttpRequest], Any]
    close: str = ""
    html_class: Callable[[HttpRequest], str] | None = None


_LAYERS: dict[str, Layer] = {}
# radiocrestin.ro, for upstream: classes an app puts on <html> without drawing a layer (e.g. "el-lists-centred").
_HTML_CLASSES: list[Callable[[HttpRequest], str]] = []


def register(
    id: str,
    *, render: Callable[[HttpRequest], Any], close: str = "",
    html_class: Callable[[HttpRequest], str] | None = None,
) -> None:  # fmt: skip
    """A layer on every page, for signed-in people (an app's `ready`)."""
    _LAYERS[id] = Layer(id, render, close, html_class)


def register_html_class(html_class: Callable[[HttpRequest], str]) -> None:
    """Classes on <html> from the first paint, chosen per request ("" for none), from an app that draws no layer
    (an app's `ready`). radiocrestin.ro, for upstream."""
    _HTML_CLASSES.append(html_class)


def registered() -> list[Layer]:
    """The registered layers, in the order they were registered."""
    return list(_LAYERS.values())


def for_request(request: HttpRequest) -> list[dict[str, Any]]:
    """The layers to draw: id, close URL ("" when it has none) and HTML;
    none for a held account."""
    from django.urls import NoReverseMatch, reverse  # noqa: PLC0415

    from . import shell  # noqa: PLC0415

    if shell.held(request):
        return []
    drawn = []
    for layer in _LAYERS.values():
        try:
            close = reverse(layer.close) if layer.close else ""
        except NoReverseMatch:
            close = ""
        drawn.append({"id": layer.id, "close": close, "html": layer.render(request)})
    return drawn


def html_classes(request: HttpRequest) -> str:
    """The classes the layers put on <html> for this request ("" for none,
    and for a held account)."""
    from . import shell  # noqa: PLC0415

    if shell.held(request):
        return ""
    sources = [layer.html_class for layer in _LAYERS.values() if layer.html_class] + _HTML_CLASSES
    found = (source(request) for source in sources)
    return " ".join(cls for cls in found if cls)
