"""The theme's small template tags (`{% load ui %}`, themes/dashboard/DESIGN_SYSTEM.md).

- `{% icon "search" %}`: one of our icons, inline (size=16 class="" label="");
  the stroke follows the size (icons.stroke_for); Material Symbols names are
  mapped to ours (icons.MATERIAL). `stroke=` is deprecated: still accepted
  and ignored; drop it, a later version will refuse it.
- `{% pill "ok" text %}`: a status pill, word plus colour.
- `{% when value %}`: a time as "6h ago" in the reader's language, the exact
  time on hover; ui.js keeps it current. `{{ value|ago }}` gives the text alone.
- `{% attrs mapping %}`: escaped HTML attributes from a dict (component args).
"""

from __future__ import annotations

import datetime as dt
import json
import re
from typing import TYPE_CHECKING, Any

from django import template
from django.utils import formats, timezone, translation
from django.utils.html import format_html, format_html_join, strip_tags
from django.utils.safestring import SafeString, mark_safe
from django.utils.translation import gettext as _
from django.utils.translation import ngettext
from superapp.apps.admin_portal.ui.icons import MATERIAL, PATHS, stroke_for

if TYPE_CHECKING:
    from collections.abc import Mapping

register = template.Library()


@register.simple_tag
def project_name() -> str:
    """The project's name where no request's context is (the error pages):
    `{% project_name as project_name %}`."""
    from superapp.apps.admin_portal.ui import project  # noqa: PLC0415

    return project.name()


TONES = {
    "ok": "ok", "success": "ok", "warn": "warn", "warning": "warn", "bad": "bad",
    "danger": "bad", "error": "bad", "info": "info", "neutral": "neutral", "brand": "brand",
    "primary": "brand", "urgent": "urgent", "positive": "ok", "negative": "bad",
}  # fmt: skip


_GLYPH = re.compile(r"[a-z0-9_]{2,40}")


def icon_name(name: str) -> str | None:
    """Our icon for `name` (ours or a Material Symbols name), or None."""
    if name in PATHS:
        return name
    return MATERIAL.get(name)


@register.simple_tag
def icon(name: str, size: int = 16, stroke: object = None, css: str = "", label: str = "") -> SafeString:
    """`stroke` is deprecated: accepted for older templates and ignored, the weight follows `size` (icons.stroke_for)."""
    del stroke
    found = icon_name(name)
    hidden = mark_safe(' aria-hidden="true"')
    a11y = format_html(' role="img" aria-label="{}"', label) if label else hidden
    if found is None:
        if name and _GLYPH.fullmatch(str(name)):
            # A Material Symbols name we have no SVG for (a project's sidebar icon): Unfold's font draws it.
            return format_html(
                '<span class="material-symbols-outlined el-ic{}" style="font-size:{}px"{}>{}</span>',
                f" {css}" if css else "",
                size,
                a11y,
                name,
            )
        found = "info"
    return format_html(
        '<svg class="el-ic{}" width="{}" height="{}" viewBox="0 0 24 24" fill="none" '
        'stroke="currentColor" stroke-width="{}" stroke-linecap="round" '
        'stroke-linejoin="round"{}>{}</svg>',
        f" {css}" if css else "",
        size,
        size,
        stroke_for(size),
        a11y,
        mark_safe(PATHS[found]),  # noqa: S308 - our own constant SVG paths
    )


@register.simple_tag
def pill(tone: str, text: object, title: str = "") -> SafeString:
    css = TONES.get(tone, "neutral")
    if title:
        return format_html('<span class="el-pill el-p-{}" title="{}">{}</span>', css, title, text)
    return format_html('<span class="el-pill el-p-{}">{}</span>', css, text)


@register.filter
def lookup(mapping: Mapping[str, Any] | None, key: object) -> Any:
    """mapping[key], or None: {{ icons|lookup:name }}."""
    return (mapping or {}).get(str(key))


@register.filter
def ui_blank(value: object) -> bool:
    """True when rendered HTML holds no text (an icon-only button)."""
    return not strip_tags(str(value or "")).strip()


@register.filter
def tone(value: str) -> str:
    """A tone name for a status word Unfold or an app uses (success -> ok)."""
    return TONES.get(str(value), "neutral")


@register.simple_tag
def look_attrs(obj: Any) -> SafeString:
    """{% look_attrs order %} on a link to its page: a plain click opens its
    quick look over this page (ui.admin.look_attrs)."""
    from superapp.apps.admin_portal.ui.admin import look_attrs as found  # noqa: PLC0415

    return attrs(found(obj)) if obj is not None else mark_safe("")


@register.simple_tag
def attrs(mapping: Mapping[str, Any] | None) -> SafeString:
    if not mapping:
        return mark_safe("")
    return format_html_join("", ' {}="{}"', ((key, value) for key, value in mapping.items() if value is not None))


# Relative times, as the browser's Intl.RelativeTimeFormat writes them
# (numeric "auto"; style "narrow" in English: "6h ago", "short" in German:
# "vor 25 Min."), so the server's text and when.js's refresh agree.
_UNITS = (("second", 45), ("minute", 3600), ("hour", 86400), ("day", 86400 * 7),
          ("week", 86400 * 30), ("month", None))  # fmt: skip
_PAST = {
    "en": {"now": "now", "minute": "{n}m ago", "hour": "{n}h ago", "day": "{n}d ago",
           "day1": "yesterday", "week": "{n}w ago", "week1": "last wk.", "month": "{n}mo ago",
           "month1": "last mo."},
    "de": {"now": "jetzt", "minute": "vor {n} Min.", "hour": "vor {n} Std.",
           "day": "vor {n} Tagen", "day1": "gestern", "day2": "vorgestern",
           "week": "vor {n} Wochen", "week1": "letzte Woche",
           "month": "vor {n} Monaten", "month1": "letzten Monat"},
    # Romanian in Intl's short style, as German (when.js): "acum 5 min.", not the narrow "-5 m".
    "ro": {"now": "acum", "minute": "acum {n} min.", "hour": "acum {n} h", "day": "acum {n} zile",
           "day1": "ieri", "day2": "alaltăieri", "week": "acum {n} săpt.", "week1": "săpt. trecută",
           "month": "acum {n} luni", "month1": "luna trecută"},
}  # fmt: skip
_FUTURE = {
    "en": {"minute": "in {n}m", "hour": "in {n}h", "day": "in {n}d", "day1": "tomorrow",
           "week": "in {n}w", "week1": "next wk.", "month": "in {n}mo", "month1": "next mo."},
    "de": {"minute": "in {n} Min.", "hour": "in {n} Std.", "day": "in {n} Tagen",
           "day1": "morgen", "day2": "übermorgen", "week": "in {n} Wochen",
           "week1": "nächste Woche", "month": "in {n} Monaten", "month1": "nächsten Monat"},
    "ro": {"minute": "peste {n} min.", "hour": "peste {n} h", "day": "peste {n} zile", "day1": "mâine",
           "day2": "poimâine", "week": "peste {n} săpt.", "week1": "săpt. viitoare", "month": "peste {n} luni",
           "month1": "luna viitoare"},
}  # fmt: skip
_SECONDS = {"minute": 60, "hour": 3600, "day": 86400, "week": 604800, "month": 2592000}


def relative(value: dt.datetime, now: dt.datetime | None = None, lang: str = "") -> str:
    lang = (lang or translation.get_language() or "en")[:2]
    lang = lang if lang in _PAST else "en"
    seconds = round((value - (now or timezone.now())).total_seconds())
    size = abs(seconds)
    unit = next(name for name, limit in _UNITS if limit is None or size < limit)
    if unit == "second":
        return _PAST[lang]["now"]
    n = round(size / _SECONDS[unit])
    table = _PAST[lang] if seconds < 0 else _FUTURE[lang]
    if n in (1, 2) and f"{unit}{n}" in table:
        return table[f"{unit}{n}"]
    return table[unit].format(n=n)


@register.filter
def ui_short_date(value: dt.date | dt.datetime | None) -> SafeString | str:
    """{{ payment.created|ui_short_date }}: "10 Dec, 14:11" (the year only when it isn't this one; the project's
    formats) in a <time> with the full date on hover, as tables and record pages write dates (ui.table.short_date)."""
    from superapp.apps.admin_portal.ui.table import short_date  # noqa: PLC0415

    return short_date(value)


@register.filter
def ago(value: dt.datetime | None) -> str:
    return relative(value) if value else "-"


@register.simple_tag
def when(value: dt.datetime | dt.date | None, empty: str = "-") -> SafeString:
    if not value:
        return format_html('<span class="el-muted">{}</span>', empty)
    if not isinstance(value, dt.datetime):
        return format_html("<span>{}</span>", formats.date_format(value, "DATE_FORMAT"))
    local = timezone.localtime(value) if timezone.is_aware(value) else value
    return format_html(
        '<time class="el-when" datetime="{}" title="{}" data-ui-ago>{}</time>',
        value.isoformat(),
        formats.date_format(local, "DATETIME_FORMAT"),
        relative(value),
    )


# Django messages: success and info (and debug) as toasts, warnings and errors
# in the page (unfold/helpers/messages.html, ui/shell/toasts.html).
_WARNING = 30


@register.filter
def toast_action(message: Any) -> dict[str, str] | None:
    """The toast's next step (ui/utilities/toasts.py action_tags), or None."""
    from superapp.apps.admin_portal.ui.toasts import action_of  # noqa: PLC0415

    return action_of(message)


@register.filter
def toast_messages(messages: Any) -> list[Any]:
    return [message for message in messages or () if message.level < _WARNING]


@register.filter
def inline_messages(messages: Any) -> list[Any]:
    return [message for message in messages or () if message.level >= _WARNING]


def _call(target: Any, request: Any) -> Any:
    """A sidebar callback: a callable or a dotted path to one, called with the request."""
    if not target:
        return None
    if isinstance(target, str):
        from django.utils.module_loading import import_string  # noqa: PLC0415

        target = import_string(target)
    return target(request) if callable(target) else target


@register.simple_tag(takes_context=True)
def nav_extras(context: Any, item: Mapping[str, Any]) -> dict[str, Any]:
    """A sidebar item's number: "ui_count" (text such as "3/9") and "badge"
    (Unfold's key: a number that needs you), each a callable or dotted path;
    "ui_count_refresh": where the count fetches itself again once the page
    is there, when the one drawn may be behind (None: it isn't). None of them
    for a held account (shell.held): they are the deployment's numbers, and a
    count that fetched itself from a page such an account is held on was
    an endless reload."""
    from superapp.apps.admin_portal.ui import shell  # noqa: PLC0415

    request = context.get("request")
    if shell.held(request):
        return {"count": None, "refresh": None, "badge": None}
    count = _call(item.get("ui_count"), request)
    # Unfold resolves a "badge" import path to "badge_callback"; the sidebar builder's "count" is already text.
    badge = item.get("badge_callback")
    if badge is None:
        badge = item.get("badge")
        badge = badge(request) if callable(badge) else badge
    return {
        "count": count,
        "refresh": _call(item.get("ui_count_refresh"), request) if count else None,
        "badge": badge,
    }


@register.simple_tag(takes_context=True)
def ui_held(context: Any) -> bool:
    """Whether this page's account is held (shell.held: it may open only its
    own account pages for now), or nobody said that it is not: the shell's
    templates then leave out what comes from outside the page (the Settings
    dialog and its link, the apps' layers, the search, the sidebar's
    numbers, the speculation rules)."""
    from superapp.apps.admin_portal.ui import shell  # noqa: PLC0415

    return shell.held(context.get("request"))


@register.simple_tag(takes_context=True)
def ui_role_label(context: Any) -> str:
    """The account's role in the project's words (shell.role_label: SUPERAPP_ROLE_LABEL), or "" for the theme's."""
    from superapp.apps.admin_portal.ui import shell  # noqa: PLC0415

    return shell.role_label(context.get("request"))


@register.filter
def ui_not_while_held(item: Mapping[str, Any]) -> bool:
    """A sidebar item a held account is not offered: every other link sends
    it back to its page with the reason, these could not. One that opens
    something over the page it is on (only a query: nothing over the page is
    drawn for it), and one that opens in a new tab (the API documentation:
    its refusal there would be the API's JSON)."""
    link = str(item.get("link_callback") or item.get("link") or "")
    return link.startswith("?") or (item.get("link_attrs") or {}).get("target") == "_blank"


@register.simple_tag
def ui_icon_words() -> SafeString:
    """`data-icon-words` on <body>: the words for controls that are only an
    icon of Unfold's (a search button, a file's download and upload), which
    js/components/a11y.js gives them as their name."""
    words = {
        "search": _("Search"),
        "download": _("Download"),
        "file_upload": _("Choose a file"),
        "upload": _("Choose a file"),
        "close": _("Close"),
        "more_vert": _("More"),
        "more_horiz": _("More"),
    }
    return format_html(' data-icon-words="{}"', json.dumps({k: str(v) for k, v in words.items()}))


@register.filter
def ui_dom_id(value: object) -> str:
    """An id part from a link or name ("/admin/shop/order/" ->
    "admin-shop-order"): the same text gives the same id, so a
    fragment's out-of-band copy finds its element (nav_numbers_oob.html)."""
    return "-".join(re.findall(r"[a-z0-9]+", str(value).lower())) or "x"


@register.simple_tag(takes_context=True)
def ui_layers(context: Any) -> list[dict[str, Any]]:
    """The layers apps put over every page (utilities/layers.py), for the skeleton."""
    from superapp.apps.admin_portal.ui import layers  # noqa: PLC0415

    request = context.get("request")
    return layers.for_request(request) if request is not None else []


@register.simple_tag(takes_context=True)
def ui_layer_classes(context: Any) -> str:
    """The classes those layers put on <html> ("" for none)."""
    from superapp.apps.admin_portal.ui import layers  # noqa: PLC0415

    request = context.get("request")
    return layers.html_classes(request) if request is not None else ""


@register.simple_tag
def url_or_empty(name: str) -> str:
    """reverse(name), or "" while that page doesn't exist yet."""
    from django.urls import NoReverseMatch, reverse  # noqa: PLC0415

    try:
        return reverse(name)
    except NoReverseMatch:
        return ""


PATH_SEPARATOR = " › "  # a page's place in a "Go to" result's title: "Settings › Mail"


@register.filter
def ui_rows(results: Any) -> list[dict[str, Any]]:
    """Palette results as rows grouped by kind (``description``), "Go to" first, the other kinds in the order they
    first come, numbered 1, 2, ... in the order shown (the keyboard's position in Unfold's searchCommand). A title
    written as a path ("Settings › Mail") is split into its ancestors (``crumbs``) and its ``name``."""
    rows = []
    for item in results or ():
        title = str(item.title)
        *crumbs, name = title.split(PATH_SEPARATOR)
        rows.append({
            "title": title, "name": name, "crumbs": crumbs, "description": item.description, "link": item.link,
            "icon": item.icon, "sub": getattr(item, "sub", ""), "tag": getattr(item, "tag", ""),
        })  # fmt: skip
    go_to = str(_("Go to"))
    first: dict[str, int] = {}
    for row in rows:
        first.setdefault(str(row["description"]), len(first))
    rows.sort(key=lambda row: (str(row["description"]) != go_to, first[str(row["description"])]))
    for index, row in enumerate(rows, start=1):
        row["ui_index"] = index
    return rows


@register.filter
def ui_highlight(text: Any, term: Any) -> SafeString:
    """``text`` escaped, each match of ``term`` (any case) marked: the palette's results."""
    text, term = str(text or ""), str(term or "").strip()
    if not term:
        return format_html("{}", text)
    parts = re.split(f"({re.escape(term)})", text, flags=re.IGNORECASE)
    marked = [format_html('<mark class="el-pal-mark">{}</mark>', part) if i % 2 else part for i, part in enumerate(parts)]
    return format_html_join("", "{}", ((part,) for part in marked))


@register.simple_tag(takes_context=True)
def palette_suggestions(context: Any) -> list[Any]:
    """What the palette offers before anything is typed: pages and actions
    (nothing for a held account, shell.held: it has no palette)."""
    from superapp.apps.admin_portal.ui import shell  # noqa: PLC0415
    from superapp.apps.admin_portal.ui.search import suggestions  # noqa: PLC0415

    request = context.get("request")
    return [] if shell.held(request) else suggestions(request)


@register.simple_tag(takes_context=True)
def ui_prefs(context: Any) -> dict[str, str]:
    """The signed-in person's stored theme, density, motion and page width (or {})."""
    from superapp.apps.admin_portal.ui.preferences import prefs_of  # noqa: PLC0415

    request = context.get("request")
    return prefs_of(request) if request is not None else {}


@register.simple_tag(takes_context=True)
def ui_theme(context: Any) -> str:
    """The signed-in person's stored theme (light, dark, auto), or ""."""
    from superapp.apps.admin_portal.ui.preferences import theme_of  # noqa: PLC0415

    request = context.get("request")
    return theme_of(request) if request is not None else ""


@register.filter
def ui_without_drawer(path: str) -> str:
    """A path with its query, without the open drawer (`?drawer=`, ui/containers.py): for a form's `next` or a
    refresh of the page's own content, which must not reopen the drawer."""
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit  # noqa: PLC0415

    from superapp.apps.admin_portal.ui.containers import DRAWER_VAR  # noqa: PLC0415

    parts = urlsplit(str(path))
    query = [(name, value) for name, value in parse_qsl(parts.query, keep_blank_values=True) if name != DRAWER_VAR]
    return urlunsplit(parts._replace(query=urlencode(query)))


@register.filter
def ui_keep_params(query: Any, drop: str = "q,p,look") -> list[tuple[str, str]]:
    """The query's (name, value) pairs except `drop` (comma-separated): the
    hidden inputs that keep a list's state when its search changes. The open
    drawer (`?drawer=`, ui/containers.py) is the page's state, never kept."""
    from superapp.apps.admin_portal.ui.containers import DRAWER_VAR  # noqa: PLC0415

    dropped = {*drop.split(","), DRAWER_VAR}
    return [(name, value) for name, values in query.lists() if name not in dropped for value in values]


@register.filter
def ui_editable(fieldset: Any) -> bool:
    """A fieldset of an admin form with at least one field to edit."""
    return any(not field.is_readonly for line in fieldset for field in line)


@register.filter
def ui_wide(field: Any) -> bool:
    """A field that is the whole card (no label column): a form field with
    `ui_wide = True`, or a read-only admin display marked `ui_wide = True`
    (e.g. a user's recent activity, whose card already names it)."""
    if not getattr(field, "is_readonly", False):
        return bool(getattr(getattr(field.field, "field", None), "ui_wide", False))
    name = field.field.get("field") if isinstance(field.field, dict) else None
    shown = getattr(getattr(field, "model_admin", None), str(name), None) if name else None
    return bool(getattr(shown, "ui_wide", False))


@register.filter
def ui_show_when(bound: Any) -> str:
    """The attributes of a row that applies only for one value of another
    field (the form field's `ui_show_when = (field, value)`): hidden now
    when that field has another value; show_when.js follows changes."""
    rule = getattr(getattr(bound, "field", None), "ui_show_when", None)
    form = getattr(bound, "form", None)
    if not rule or form is None or rule[0] not in form.fields:
        return ""
    name, wanted = rule
    current = form[name].value()
    return format_html(
        ' data-show-when="{}" data-show-is="{}"{}',
        form.add_prefix(name),
        wanted,
        "" if str(current or "") == str(wanted) else mark_safe(" hidden"),
    )


@register.filter
def ui_value(bound: Any) -> object:
    """A form field's saved value as words, for a card in read mode: the
    choice's label, the related object's name, Yes/No, or "-". A form field
    with a `ui_read(value)` callable shows what that returns (e.g. "No notes
    yet." for an empty one); a field that isn't the model's shows its
    initial value."""
    from django import forms  # noqa: PLC0415
    from django.contrib.auth.forms import ReadOnlyPasswordHashWidget  # noqa: PLC0415

    from superapp.apps.admin_portal.widgets.rich_text import RichTextWidget, rich_text_html  # noqa: PLC0415
    from django.utils.translation import gettext  # noqa: PLC0415

    form = getattr(bound, "form", None)
    instance = getattr(form, "instance", None)
    name = getattr(bound, "name", "")
    initial = bound.value() if hasattr(bound, "value") else None
    widget = getattr(getattr(bound, "field", None), "widget", None)
    if isinstance(widget, ReadOnlyPasswordHashWidget):
        # A password's hash is never shown: the widget says whether one is set and links to its form.
        return bound.as_widget()
    if isinstance(widget, forms.PasswordInput) or "secret" in type(widget).__name__.lower():
        # Credentials (admin_portal's secret_fields, password inputs) stay masked in read mode.
        from superapp.apps.admin_portal.widgets.secret import masked  # noqa: PLC0415

        return masked(initial)
    if instance is not None and getattr(instance, "pk", None) is not None:
        display = getattr(instance, f"get_{name}_display", None)
        value = display() if callable(display) else getattr(instance, name, initial)
    else:
        value = initial
    reader = getattr(getattr(bound, "field", None), "ui_read", None)
    if callable(reader):
        return reader(value)
    if value is None or value in ("", [], {}):
        return format_html('<span class="el-muted">{}</span>', "-")
    if isinstance(value, bool):
        return gettext("Yes") if value else gettext("No")
    if isinstance(value, dict | list):
        return ngettext("%(count)d value", "%(count)d values", len(value)) % {"count": len(value)}
    if isinstance(widget, RichTextWidget):
        return rich_text_html(str(value))
    if isinstance(widget, forms.Textarea) or "markdown" in type(widget).__name__.lower():
        # Text written in lines (notes, Markdown) keeps its lines.
        return format_html('<span class="whitespace-pre-line">{}</span>', value)
    return value


@register.simple_tag
def ui_boost_safe(link: object) -> bool:
    """A link boosted navigation may load into the page (htmx.is_boost_safe):
    our UIPages, the dashboard and the theme's lists. Anything else loads
    fully (and is prerendered on hover)."""
    from urllib.parse import urlsplit  # noqa: PLC0415

    from django.urls import Resolver404, resolve  # noqa: PLC0415
    from superapp.apps.admin_portal.ui.htmx import is_boost_safe  # noqa: PLC0415

    path = urlsplit(str(link or "")).path
    if not path.startswith(_admin_prefix()):
        return False
    try:
        return is_boost_safe(resolve(path))
    except Resolver404:
        return False


# What prerendering on hover leaves out: links that only look like pages
# (htmx, boosted themselves or inside a boosted part), downloads, quick
# looks, and GETs that change something. (A prerendered page that answered
# "confirm it is you" would be shown later instead of the page itself.)
SPECULATION_SKIP_SELECTOR = (
    "[hx-boost=true] a:not([hx-boost=false]), a[hx-boost=true], [download], [data-no-prefetch]," " [hx-get], [hx-post]"
)
# Under the admin's prefix ("/admin/" by default).
SPECULATION_SKIP_PATHS = (
    "*/export/*",
    "*/import/*",
    "*?*look=*",
    "logout/*",
    "ui/preferences/*",
)


def _admin_prefix() -> str:
    """The admin's path prefix ("/admin/")."""
    from django.urls import reverse  # noqa: PLC0415

    return reverse("admin:index")


@register.simple_tag(takes_context=True)
def ui_speculation_rules(context: template.Context) -> SafeString:
    """The speculation rules of a signed-in page (skeleton.html): prerender a
    link under the admin's prefix the pointer rests on, except the SPECULATION_SKIP_* ones and
    the sidebar's boosted pages. Those are left out by path, not only by the
    link: Chrome prerenders a URL when any link to it qualifies (the home
    page may link to one of them too), and the boosted request would then
    wait for that prerender."""
    import json  # noqa: PLC0415
    from urllib.parse import urlsplit  # noqa: PLC0415

    boosted: list[str] = []
    for group in context.get("sidebar_navigation") or []:
        items = [entry for item in group.get("items") or [] for entry in [item, *_children(item)]]
        for item in items:
            link = item.get("link_callback") or item.get("link")
            path = urlsplit(str(link or "")).path
            if item.get("has_permission") and ui_boost_safe(link) and path not in boosted:
                boosted.append(path)
    prefix = _admin_prefix()
    where: list[dict[str, Any]] = [
        {"href_matches": f"{prefix}*"},
        {"not": {"selector_matches": SPECULATION_SKIP_SELECTOR}},
        *({"not": {"href_matches": f"{prefix}{path}"}} for path in SPECULATION_SKIP_PATHS),
    ]
    if boosted:
        where.append({"not": {"href_matches": [{"pathname": path} for path in boosted]}})
    rules = {"prerender": [{"where": {"and": where}, "eagerness": "moderate"}]}
    # In a <script>: no "<" (no way to close the element early).
    return mark_safe(json.dumps(rules).replace("<", "\\u003c"))  # noqa: S308 - JSON, "<" escaped


@register.filter
def json_attr(value: Any) -> str:
    """A value as JSON for a data attribute (autoescape makes it safe there)."""
    import json  # noqa: PLC0415

    return json.dumps(value, ensure_ascii=False) if value != "" else ""


@register.simple_tag(takes_context=True)
def ui_row_menu(context: Any, cl: Any, instance: Any) -> list[Any]:
    """A list row's "…" menu (unfold/helpers/actions_row.html): Open, the
    admin's `actions_row` (else its `actions_detail`, as on the record page;
    destructive ones in red), History (`ui_history_label` names it, e.g. "Log").
    `ui_row_menu = False` turns it off."""
    from django.urls import NoReverseMatch, reverse  # noqa: PLC0415
    from django.utils.translation import gettext  # noqa: PLC0415
    from superapp.apps.admin_portal.ui.admin import action_nav  # noqa: PLC0415
    from superapp.apps.admin_portal.ui.pages import MenuItem  # noqa: PLC0415

    admin = cl.model_admin
    # The result list's own context has no request: the change list keeps it.
    request = getattr(cl, "request", None) or context.get("request")
    if not getattr(admin, "ui_row_menu", True) or instance is None or request is None:
        return []
    opts = cl.opts

    def url(name: str) -> str:
        try:
            return reverse(f"admin:{opts.app_label}_{opts.model_name}_{name}", args=[instance.pk])
        except NoReverseMatch:
            return ""

    known = getattr(request, "_ui_objects", None)
    if known is None:
        known = request._ui_objects = {}
    known[(admin.model, str(instance.pk), None)] = instance  # admin.get_object finds it
    items = [MenuItem(gettext("Open"), href=url("change"), icon="arrow")]
    row = bool(getattr(admin, "actions_row", ()))
    provided = admin.actions_row if row else getattr(admin, "actions_detail", ())
    buttons, menu = action_nav(admin, request, provided, instance.pk, row=row)
    actions = [
        MenuItem(
            b.label,
            href=b.href,
            icon=b.icon,
            attrs=b.attrs,
            danger="danger" in b.css,
            post=b.post,
            token=b.token,
        )
        for b in buttons
    ] + [m for m in menu if not m.separator]
    actions.sort(key=lambda item: item.danger)  # the destructive ones last
    if actions:
        items += [MenuItem(separator=True), *actions]
    history = url("history")
    if history:
        label = getattr(admin, "ui_history_label", None) or gettext("History")
        items += [
            MenuItem(separator=True),
            MenuItem(str(label), href=history, icon="history"),
        ]
    return items


def _children(item: dict[str, Any]) -> list[Any]:
    """A sidebar item's sub-items (a function: Cython 3 can't compile an
    `or` inside a starred display)."""
    children: list[Any] = item.get("ui_children") or []
    return children


@register.simple_tag
def ui_paginator_number(cl: Any, i: Any) -> str:
    """Unfold's paginator_number (unfold/helpers/pagination_default.html) without eval: a page link that keeps the
    address's #tab through $goKeepingHash (themes/base/js/csp.js), not an expression reading window.location."""
    from django.contrib.admin.views.main import PAGE_VAR  # noqa: PLC0415
    from django.template.loader import render_to_string  # noqa: PLC0415
    from unfold.views import DatasetChangeList  # noqa: PLC0415

    if i == cl.page_num:
        return render_to_string("unfold/helpers/pagination_current_item.html", {"number": i})
    page_param = f"{cl.model._meta.model_name}-p" if isinstance(cl, DatasetChangeList) else PAGE_VAR
    return format_html(
        '<a href="{}"{} x-data x-on:click.prevent="$goKeepingHash($el.href)">{}</a> ',
        cl.get_query_string({page_param: i}),
        mark_safe(' class="end"' if i == cl.paginator.num_pages else ""),  # noqa: S308 - a fixed string
        i,
    )


@register.filter
def ui_changeform_condition(field: Any) -> Any:
    """Unfold's changeform_condition (unfold/helpers/fieldset_row.html) without eval: a select2 or related-field
    select writes its value into the form's conditional-fields data through x-select-model (themes/base/js/csp.js),
    where Unfold writes jQuery statements into x-init."""
    from django.contrib.admin.widgets import RelatedFieldWidgetWrapper  # noqa: PLC0415
    from unfold.templatetags.unfold import changeform_condition  # noqa: PLC0415
    from unfold.widgets import UnfoldAdminSelect2Widget  # noqa: PLC0415

    if isinstance(field.field, dict):
        return field
    widget = field.field.field.widget
    select = widget.widget if isinstance(widget, RelatedFieldWidgetWrapper) else widget
    if isinstance(widget, RelatedFieldWidgetWrapper) or isinstance(widget, UnfoldAdminSelect2Widget):
        select.attrs["x-model.fill"] = field.field.name
        select.attrs.pop("x-init", None)
        select.attrs["x-select-model"] = field.field.name
        return field
    return changeform_condition(field)


@register.simple_tag
def ui_static(path: str) -> str:
    """A static file's URL with its content's hash as `?v=` (ui/assets.py): a rebuilt stylesheet is fetched
    again although the storage keeps file names as they are."""
    from superapp.apps.admin_portal.ui.assets import versioned  # noqa: PLC0415

    return versioned(path)


@register.simple_tag(takes_context=True)
def csp_nonce_attr(context: Any) -> SafeString:
    """` nonce="…"` for an inline <script> when Django's CSP context processor gives the page a nonce.

    Django's nonce is lazy and false until it is first used (only a used nonce goes into the header): it is tested
    for None, not for truth, so that this use makes it.
    """
    nonce = context.get("csp_nonce")
    return format_html(' nonce="{}"', str(nonce)) if nonce is not None else mark_safe("")  # noqa: S308 - empty
