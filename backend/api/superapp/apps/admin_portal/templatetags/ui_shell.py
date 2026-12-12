"""The shell's template tags (`{% load ui_shell %}`): the sidebar, the top bar, the setup guide and the sign-in page.

- `{% ui_create_entries as entries %}`: the top bar's Create menu, "New <model>" for the models the user may add,
  each with its one line (`ui_create_description`), its "c" chord key and how it opens.
- `{% ui_go_shortcuts as entries %}`: the "g" chords to the sidebar's pages (the shortcuts drawer).
- `{{ request.path|ui_within:settings_url }}`: whether a path is that page or under it (the settings gear).
- `{% ui_help_url as help_url %}`: where the top bar's help button goes ("" hides it).
- `{% ui_rail as rail %}`: whether the sidebar is drawn as the rail (64 px of icons).
- `{{ link|ui_skeleton_for }}`: the skeleton a boosted page change shows while that page loads.
- `{% ui_guide guide as state %}`: a setup guide's progress (ui/components/setup_guide.html).
- `{{ form.field|ui_widget:"el-input" }}`: a form field drawn with the theme's input classes.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from django import template
from django.conf import settings
from django.urls import NoReverseMatch, Resolver404, resolve, reverse
from django.utils.text import capfirst
from django.utils.translation import gettext as _

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from django.forms import BoundField
    from django.utils.safestring import SafeString

register = template.Library()

CREATE_MENU_SIZE = 8  # the rest stay one search away: the palette finds every "New ..."


def _sidebar_links(groups: Iterable[Mapping[str, Any]] | None) -> list[str]:
    """Every link of the sidebar, sub-items included, in the order shown."""
    links: list[str] = []

    def walk(items: Iterable[Mapping[str, Any]]) -> None:
        for item in items:
            link = str(item.get("link_callback") or item.get("link") or "")
            if link and link != "#":
                links.append(urlsplit(link).path)
            walk(item.get("ui_children") or item.get("items") or ())

    for group in groups or ():
        walk(group.get("items") or ())
    return links


def chord_keys(names: Iterable[str], taken: Iterable[str] = ()) -> list[str]:
    """A key for each name, each key once: first the first letter of one of its words, for every name in order (so
    "Invoices" keeps its "i" even after "Prices"), then another of its letters for the names left, else "" (no
    chord). "Payments", "Payouts", "Customers" -> "p", "a", "c"."""
    words = [str(name).lower().split() for name in names]
    used = set(taken)
    keys = [""] * len(words)

    def claim(index: int, candidates: Iterable[str]) -> None:
        key = next((char for char in candidates if char.isascii() and char.isalnum() and char not in used), "")
        if key:
            used.add(key)
            keys[index] = key

    for index, parts in enumerate(words):
        claim(index, [word[0] for word in parts])
    for index, parts in enumerate(words):
        if not keys[index]:
            claim(index, [char for word in parts for char in word[1:]])
    return keys


def _model_admins_by_changelist(site: Any) -> dict[str, Any]:
    found = {}
    for model, model_admin in site._registry.items():
        meta = model._meta
        link = _reverse(f"{site.name}:{meta.app_label}_{meta.model_name}_changelist")
        if link:
            found[link] = model_admin
    return found


@register.simple_tag(takes_context=True)
def ui_create_entries(context: template.Context) -> list[dict[str, str]]:
    """"New <model>" for the models the user may add (search.creatable: the same permissions as the palette's), each
    with its one line (the ModelAdmin's `ui_create_description`, else none), its key after "c" (`c c` New customer)
    and its container: "drawer" (the add form over the page, R1's `data-ui-drawer`), or "page" for an admin that
    edits documents full page (`ui_editor = "document"`).

    The models the sidebar links to come first, in its order: they are what the project puts forward. Nothing for
    a held account (shell.held) or without a request. Worked out once per request (the top bar and the shortcuts
    drawer both list them)."""
    from superapp.apps.admin_portal.ui import shell  # noqa: PLC0415
    from superapp.apps.admin_portal.ui.search import _site, creatable  # noqa: PLC0415

    request = context.get("request")
    if request is None or shell.held(request) or not getattr(request.user, "is_staff", False):
        return []
    memo = request.__dict__.get("_ui_create_entries")
    if memo is not None:
        return memo
    links = _sidebar_links(context.get("sidebar_navigation"))
    order = {link: index for index, link in reversed(list(enumerate(links)))}
    entries = sorted(creatable(request), key=lambda found: (order.get(found[0], len(order)), found[1].title))
    entries = entries[:CREATE_MENU_SIZE]
    admins = _model_admins_by_changelist(_site())
    names = [
        admins[changelist].model._meta.verbose_name if changelist in admins else entry.title
        for changelist, entry in entries
    ]
    made = []
    for (changelist, entry), key in zip(entries, chord_keys(names), strict=True):
        model_admin = admins.get(changelist)
        document = getattr(model_admin, "ui_editor", "") == "document"
        made.append({
            "title": entry.title, "link": entry.link, "key": key, "container": "page" if document else "drawer",
            "description": str(getattr(model_admin, "ui_create_description", "") or ""),
        })  # fmt: skip
    request.__dict__["_ui_create_entries"] = made
    return made


def _go_links(groups: Iterable[Mapping[str, Any]] | None) -> list[tuple[str, str, str]]:
    """The sidebar's pages as (title, link, the key it names: "shortcut"), sub-items too, each link once, in the order
    shown."""
    from superapp.apps.admin_portal.ui.search import _text  # noqa: PLC0415

    found: dict[str, tuple[str, str]] = {}

    def walk(items: Iterable[Mapping[str, Any]]) -> None:
        for item in items:
            link = str(item.get("link_callback") or item.get("link") or "")
            title = _text(item.get("title"))
            if title and link and link != "#" and link not in found:
                found[link] = (title, str(item.get("shortcut") or "").lower()[:1])
            walk(item.get("ui_children") or item.get("items") or ())

    for group in groups or ():
        walk(group.get("items") or ())
    return [(title, link, key) for link, (title, key) in found.items()]


@register.simple_tag(takes_context=True)
def ui_go_shortcuts(context: template.Context) -> list[dict[str, str]]:
    """The "g" chords (the shortcuts drawer; shell.js): `g h` the start page, `g ,` Settings, then a key for each of
    the sidebar's pages in its order (a sidebar item may name its own: "shortcut": "p"), at most one per key."""
    from superapp.apps.admin_portal.ui import shell  # noqa: PLC0415

    request = context.get("request")
    if request is None or shell.held(request) or not getattr(request.user, "is_staff", False):
        return []
    home, settings_link = _reverse("admin:index"), _reverse("admin:settings")
    made = [{"title": str(_("Home")), "link": home, "key": "h"}] if home else []
    if settings_link:
        made.append({"title": str(_("Settings")), "link": settings_link, "key": ","})
    shown = {entry["link"] for entry in made}
    pages = [page for page in _go_links(context.get("sidebar_navigation")) if page[1] not in shown]
    named = {key for _title, _link, key in pages if key}
    unnamed = [title for title, _link, key in pages if not key]
    keys = iter(chord_keys(unnamed, taken={"h", ",", *named}))
    for title, link, key in pages:
        chosen = key or next(keys)
        if chosen:
            made.append({"title": title, "link": link, "key": chosen})
    return made


@register.filter
def ui_within(path: object, prefix: object) -> bool:
    """Whether ``path`` is the page ``prefix`` or one under it ("/portal/settings/mail/" within "/portal/settings/")."""
    path, prefix = str(path or ""), str(prefix or "")
    return bool(prefix) and path.startswith(prefix)


RAIL_COOKIE = "ui_sidebar"  # the person's choice from the sidebar's handle: "rail" or "full" (shell.js)


@register.simple_tag(takes_context=True)
def ui_rail(context: template.Context) -> bool:
    """Whether the sidebar is the rail: the person's choice from the handle (their `ui_sidebar` cookie), else, until
    they choose, `UNFOLD["SIDEBAR"]["rail"]` (True, or a callable given the request; Unfold's `sidebar_rail`)."""
    request = context.get("request")
    choice = request.COOKIES.get(RAIL_COOKIE) if request is not None else None
    if choice in {"rail", "full"}:
        return choice == "rail"
    return bool(context.get("sidebar_rail"))


@register.simple_tag
def ui_help_url() -> str:
    """`SUPERAPP_HELP_URL` (the project's docs), else the admin's "help" page; "" when there is neither."""
    configured = getattr(settings, "SUPERAPP_HELP_URL", "")
    if configured:
        return str(configured)
    try:
        return reverse("admin:help")
    except NoReverseMatch:
        return ""


SKELETONS = {"changelist": "table", "change": "detail", "index": "overview", "app_list": "overview"}


@register.filter
def ui_skeleton_for(link: object) -> str:
    """The skeleton shape of the page a link opens: "table" (a list), "detail" (a record), "overview" (the start
    page) or "page" (anything else)."""
    path = urlsplit(str(link or "")).path
    if not path.startswith("/"):
        return "page"
    try:
        name = resolve(path).url_name or ""
    except Resolver404:
        return "page"
    return next((shape for suffix, shape in SKELETONS.items() if name == suffix or name.endswith(f"_{suffix}")), "page")


def _reverse(name: str, *args: object) -> str:
    try:
        return reverse(name, args=args)
    except NoReverseMatch:
        return ""


def _heading_parts(context: template.Context) -> list[dict[str, Any]]:
    """The page's place, outermost first, its own name last. A model admin's page takes the admin's breadcrumbs
    (ui/crumbs.py: its list's section or name, with the person's filters; never the app): its list has none (a
    top-level page), its form the list's, a record's other pages (history, a password form) the record's too."""
    request = context.get("request")
    record = context.get("original") or context.get("object")
    title = context.get("content_title") or context.get("title") or context.get("site_title") or ""
    model_admin = _model_admin(context)
    if model_admin is None or request is None:
        return [{"title": title}]
    from superapp.apps.admin_portal.ui import crumbs as trails  # noqa: PLC0415

    name = getattr(getattr(request, "resolver_match", None), "url_name", "") or ""
    if record is not None and not isinstance(record, str):
        if name.endswith("_change"):
            return [*map(_part, trails.trail(model_admin, request, record)), {"title": record}]
        return [*map(_part, trails.within(model_admin, request, record)), {"title": title}]
    if name.endswith("_changelist"):
        return [{"title": model_admin.model._meta.verbose_name_plural}]
    return [*map(_part, trails.trail(model_admin, request)), {"title": title}]


def _model_admin(context: template.Context) -> Any:
    """The model admin whose page this is (the view's, else the context's), None on any other page."""
    request = context.get("request")
    match = getattr(request, "resolver_match", None)
    found = getattr(getattr(match, "func", None), "model_admin", None) or context.get("model_admin")
    return found if found is not None and hasattr(found, "model") else None


def _part(crumb: Any) -> dict[str, Any]:
    """A crumb (a dict with "title" and "link", or a ui.pages.Crumb: its label as written) as Unfold's header part."""
    if isinstance(crumb, dict):
        return {"title": crumb.get("title", ""), "link": crumb.get("link", ""), "plain": crumb.get("plain", False)}
    return {"title": getattr(crumb, "label", ""), "link": getattr(crumb, "href", ""),
            "plain": getattr(crumb, "plain", False), "as_entered": True}  # fmt: skip


@register.simple_tag(takes_context=True)
def ui_heading(context: template.Context) -> dict[str, Any]:
    """The title row of an Unfold page (ui/shell/page_title.html): the crumbs of its ancestors (a crumb repeating
    the next one dropped: templatetags/ui_layout.py `crumbs`) and its title."""
    from .ui_layout import crumbs  # noqa: PLC0415

    # The account pages bring their own (account_crumbs, the authentication app's context processor): allauth's
    # objects would read "Mfa > Authenticators". Dicts like Unfold's parts, or ui.pages.Crumb.
    own = [_part(crumb) for crumb in context.get("account_crumbs") or ()]
    parts = crumbs(own or _heading_parts(context))
    last = parts[-1] if parts else {"title": "", "as_entered": False}
    return {"crumbs": parts[:-1], "title": last["title"], "as_entered": last["as_entered"]}


@register.simple_tag(takes_context=True)
def ui_unfold_tabs(context: template.Context) -> str:
    """Unfold's tabs (UNFOLD["TABS"]) of the model admin page the request opened, for a page that draws its own
    header (ui/components/page_header.html puts them under it); "" on any other page."""
    from unfold.templatetags.unfold import tab_list  # noqa: PLC0415

    request = context.get("request")
    match = getattr(request, "resolver_match", None)
    model_admin = getattr(getattr(match, "func", None), "model_admin", None)
    if model_admin is None or not hasattr(model_admin.admin_site, "get_tabs_list"):
        return ""
    name = match.url_name or ""
    page = "changelist" if name.endswith("_changelist") else "changeform" if name.endswith(("_change", "_add")) else ""
    if not page:
        return ""
    tabs = model_admin.admin_site.get_tabs_list(request)
    return tab_list(template.RequestContext(request, {"request": request, "tab_list": tabs}), page, model_admin.opts)


def _crumb_href(crumb: Any) -> str:
    return str((crumb.get("link") if isinstance(crumb, dict) else getattr(crumb, "href", "")) or "")


def _crumb_plain(crumb: Any) -> bool:
    return bool(crumb.get("plain") if isinstance(crumb, dict) else getattr(crumb, "plain", False))


@register.filter
def ui_ancestors(crumbs: Iterable[Any] | None) -> list[Any]:
    """Breadcrumbs without the page itself: trailing crumbs without a link are where the reader already is (a crumb
    marked `plain` is an ancestor the person may not open: it stays)."""
    kept = list(crumbs or ())
    while kept and not _crumb_href(kept[-1]) and not _crumb_plain(kept[-1]):
        kept.pop()
    return kept


# The crumbs a trail shows in full; a longer one keeps its first and its last, the ones between behind "…".
CRUMBS_SHOWN = 3


def _crumb_item(crumb: Any) -> dict[str, Any]:
    """A crumb (ui.pages.Crumb, or one of Unfold's header parts: "title", "link", "as_entered") as the template's
    {"label", "href"}; a label gets a capital unless it is a record's name as entered."""
    if isinstance(crumb, dict):
        title = crumb.get("title", "")
        return {"label": title if crumb.get("as_entered") else capfirst(str(title)), "href": _crumb_href(crumb)}
    return {"label": getattr(crumb, "label", ""), "href": _crumb_href(crumb)}


@register.inclusion_tag("ui/components/breadcrumbs.html")
def ui_breadcrumbs(crumbs: Iterable[Any] | None, lead: bool = False) -> dict[str, Any]:
    """A page's breadcrumbs (ui/components/breadcrumbs.html): its ancestors (ui_ancestors), the middle of a long
    trail behind "…", and the one a phone shows: the nearest link back (`back`), else the nearest crumb."""
    items = [_crumb_item(crumb) for crumb in ui_ancestors(crumbs)]
    if len(items) > CRUMBS_SHOWN:
        items = [items[0], {"more": items[1:-1]}, items[-1]]
    shown = [item for item in items if "more" not in item]
    back = next((item for item in reversed(shown) if item["href"]), None)
    phone = back or (shown[-1] if shown else None)
    if phone is not None:
        phone.update(phone=True, back=back is not None)
    return {"items": items, "lead": lead}


@register.simple_tag
def ui_guide(guide: Mapping[str, Any] | None) -> dict[str, Any]:
    """A setup guide's state: its steps, how many are done, the share done (0-100) and the next step (or None)."""
    steps = list((guide or {}).get("steps") or ())
    done = sum(1 for step in steps if step.get("done"))
    return {
        "steps": steps,
        "done": done,
        "total": len(steps),
        "percent": round(100 * done / len(steps)) if steps else 0,
        "next": next((step for step in steps if not step.get("done")), None),
    }


@register.filter
def ui_widget(field: BoundField, css: str) -> SafeString:
    """The field's widget with the theme's classes in place of the form's own (Unfold's input classes)."""
    return field.as_widget(attrs={"class": css})
