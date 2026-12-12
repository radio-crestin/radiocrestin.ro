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

An app that draws no layer can still put a class on <html>, per request
(`register_html_class`, from its `ready`). The theme reads one:
`LISTS_CENTRED` puts lists (and the table skeleton while one loads) in the
same centred box as every other page, for people whose lists are a few short
rows (a partner's portal), so the page's width doesn't change between their
pages (shell.css; DESIGN_SYSTEM.md §7 "Page width"). The person's own Full
width (Settings > Appearance) still wins:

    layers.register_html_class(lambda request: layers.LISTS_CENTRED if is_partner(request.user) else "")

<html> keeps its classes through a boosted page change (only the body is
swapped), so choose them by the person (their role, their account), not by
the page.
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
_HTML_CLASSES: list[Callable[[HttpRequest], str]] = []  # classes on <html> from apps that draw no layer
LISTS_CENTRED = "el-lists-centred"  # lists in the centred box of every other page (shell.css)


def register(
    id: str,
    *, render: Callable[[HttpRequest], Any], close: str = "",
    html_class: Callable[[HttpRequest], str] | None = None,
) -> None:  # fmt: skip
    """A layer on every page, for signed-in people (an app's `ready`)."""
    _LAYERS[id] = Layer(id, render, close, html_class)


def register_html_class(html_class: Callable[[HttpRequest], str]) -> None:
    """Classes on <html> from the first paint, chosen per request ("" for none), from an app that draws no layer (an
    app's `ready`; registering the same function again changes nothing)."""
    if html_class not in _HTML_CLASSES:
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
    """The classes the layers and the apps (`register_html_class`) put on <html> for this request ("" for none, and
    for a held account)."""
    from . import shell  # noqa: PLC0415

    if shell.held(request):
        return ""
    sources = [layer.html_class for layer in _LAYERS.values() if layer.html_class] + _HTML_CLASSES
    found = (source(request) for source in sources)
    return " ".join(cls for cls in found if cls)
