"""Plain data the theme's components take (themes/dashboard/DESIGN_SYSTEM.md): a view
builds these, a component template draws them. Labels are already
translated strings (or lazy translations)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from django.utils.functional import Promise

    # Explicit alias: an implicit one turns into a plain variable when mypy
    # can't resolve Promise, and every annotation below fails with it.
    type Text = str | Promise

# The theme's status tones (pill colours): word plus colour, never colour alone.
Tone = Literal["ok", "warn", "bad", "info", "neutral", "brand"]
ButtonVariant = Literal["default", "primary", "danger", "ghost"]


@dataclass(frozen=True)
class Crumb:
    """A breadcrumb (ui/crumbs.py). Without `href` at the end of a trail it is the page itself and isn't drawn;
    `plain`: an ancestor drawn as words alone (a page the person may not open)."""

    label: Text
    href: str = ""
    plain: bool = False


@dataclass(frozen=True)
class Action:
    """A button or link: says what it does ("Add order"), with an icon."""

    label: Text
    href: str = ""
    icon: str = ""
    variant: ButtonVariant = "default"
    # Extra attributes (hx-get, data-*, aria-*): rendered escaped.
    attrs: dict[str, str] = field(default_factory=dict)
    # Keyboard hint shown on the button ("N").
    kbd: str = ""
    # Extra classes, e.g. "el-btn-dangerous" (a red ghost button).
    css: str = ""
    # A button in a form that POSTs to href with the CSRF token (an admin
    # action that changes something: utils/post_actions.py); `token` is
    # that token (templates without the request can't make it).
    post: bool = False
    token: str = field(default="", repr=False)


@dataclass(frozen=True)
class Stat:
    """One number of a stat strip: "Online 1 of 1", with context under it."""

    label: Text
    value: Text | int
    of: Text | int | None = None
    context: Text = ""
    icon: str = ""
    href: str = ""
    key: str = ""  # its data-live-key: a live page swaps only this number


@dataclass(frozen=True)
class DetailCard:
    """A card of a record page from the admin's own HTML (UIDetailMixin
    .get_ui_cards): before the fieldset named `before` ("" = after the last
    one), or on the right (`aside`)."""

    html: Text
    before: Text = ""
    aside: bool = False


@dataclass(frozen=True)
class DetailRow:
    """One row of a details list (label, value)."""

    label: Text
    value: Text | int | None
    mono: bool = False
    copy: bool = False
    href: str = ""
    hint: Text = ""
    icon: str = ""  # a small icon before the value (ui/icons.py)
    edit: str = ""  # an "Edit ✎" link after the value: a one-field dialog (ui/record.py field_edit_url)


@dataclass(frozen=True)
class MenuItem:
    """One entry of a menu ("…"): a link, a button with attributes, or a separator."""

    label: Text = ""
    href: str = ""
    icon: str = ""
    danger: bool = False
    attrs: dict[str, str] = field(default_factory=dict)
    separator: bool = False
    hint: Text = ""
    shortcut: str = ""  # its key, shown at the right ("⌘E")
    # A button in a form that POSTs to href (see Action.post).
    post: bool = False
    token: str = field(default="", repr=False)


@dataclass(frozen=True)
class NextStep:
    """The one thing to do next, with the action that does it. One step of several says how far along they are:
    `progress` in words ("3 of 5 stations checked", translated by the caller) and `percent` (0-100) for its bar, a
    progressbar to screen readers; words alone without a percent."""

    title: Text
    text: Text = ""
    action: Action | None = None
    tone: Tone = "brand"
    progress: Text = ""
    percent: float | None = None


@dataclass(frozen=True)
class Choice:
    """An option of a segmented control."""

    value: str
    label: Text
    icon: str = ""
    count: int | None = None
    # A link instead of a form value (e.g. a list's quick filter).
    href: str = ""


@dataclass(frozen=True)
class PageHeader:
    """The top of a page (ui/components/page_header.html), from a UIPage."""

    title: Text
    summary: Text | None = None
    crumbs: list[Crumb] = field(default_factory=list)
    primary: Action | None = None
    actions: list[Action] = field(default_factory=list)
    live: int | None = None
    live_mark: bool = True  # False: refreshes without the "Live" mark
    # Pills next to the title: (tone, text), e.g. ("brand", "Security").
    badges: list[tuple[Tone, Text]] = field(default_factory=list)


@dataclass(frozen=True)
class QuickFilter:
    """A status tab of a list ("Offline (3)"): `q` selects its rows (a
    django.db.models.Q, or a callable returning one when it depends on the
    time); the tab "All" comes first by itself."""

    id: str
    label: Text
    q: Any = None
    # Shown under "More" (the first few tabs stay in view).
    more: bool = False
    # Its rows are the list's `ui_apart_q` ones: only this tab shows them
    # (archived orders); "All" and the other tabs leave them out.
    apart: bool = False
