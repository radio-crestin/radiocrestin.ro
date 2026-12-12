"""Breadcrumbs (themes/dashboard/DESIGN_SYSTEM.md §8; Stripe's dashboard): the trail above a sub-page's title back to
the pages it belongs to, so the main page is one click away. Top-level pages (an overview, a list, the settings index)
have none. One template draws every trail: ui/components/breadcrumbs.html (the `ui_breadcrumbs` tag), in every page
header.

- A record's page: its list's crumb, the admin's section title (`ui_section`, "Transactions") or the list's name
  ("Customers"), a link back to the list with the person's filters (`_changelist_filters`, Django's preserved
  filters), so going back lands where they were. Under a parent (the admin's `ui_parent`, a foreign key: a price
  under its product) the parent's trail instead: its section, its list and the parent record ("Product catalogue ›
  Products › Pro plan"). `get_ui_breadcrumbs(request, obj)` on the admin replaces the whole trail.
- A record's sub-page (its history, the editor, a wizard, a credit note): the record's trail, then the record.
- The add page: the list's crumb.
- A crumb to a page the person may not open is plain text, never a link (`Crumb.plain`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.contrib.admin.templatetags.admin_urls import add_preserved_filters
from django.contrib.admin.utils import quote
from django.urls import NoReverseMatch, reverse
from django.utils.html import strip_tags
from django.utils.text import capfirst

from .pages import Crumb

if TYPE_CHECKING:
    from django.http import HttpRequest


def admin_url(model_admin: Any, name: str, *args: Any) -> str:
    """One of the admin's pages ("changelist", "change" with the key quoted), "" when its site has no such page."""
    opts = model_admin.model._meta
    site = getattr(model_admin.admin_site, "name", "admin")
    try:
        return reverse(f"{site}:{opts.app_label}_{opts.model_name}_{name}", args=[quote(arg) for arg in args])
    except NoReverseMatch:
        return ""


def list_url(model_admin: Any, request: HttpRequest, *, filters: bool = True) -> str:
    """The admin's list, with the filters the person had on it when `filters` (the request's `_changelist_filters`)."""
    url = admin_url(model_admin, "changelist")
    if not url or not filters:
        return url
    preserved = model_admin.get_preserved_filters(request) if hasattr(model_admin, "get_preserved_filters") else ""
    return add_preserved_filters({"preserved_filters": preserved, "opts": model_admin.model._meta}, url)


def section_title(model_admin: Any) -> str:
    """The title of the section the admin's list belongs to (`ui_section`: "Transactions"), "" without one."""
    section = getattr(model_admin, "ui_section", None)
    return str(section[0]) if section else ""


def list_name(model_admin: Any) -> str:
    # The list's own title (`ui_title`) when it has one, so the crumb says what the list page says.
    title = getattr(model_admin, "ui_title", None)
    return str(title) if title else capfirst(str(model_admin.model._meta.verbose_name_plural))


def _link(label: Any, href: str, allowed: bool) -> Crumb:
    """A crumb: a link when the person may open the page, else its words alone."""
    return Crumb(label, href) if allowed and href else Crumb(label, plain=True)


def list_crumb(model_admin: Any, request: HttpRequest, *, filters: bool = True) -> Crumb:
    """The crumb back to the admin's list: its section's title, else the list's name."""
    allowed = model_admin.has_view_permission(request)
    return _link(section_title(model_admin) or list_name(model_admin), list_url(model_admin, request, filters=filters),
                 allowed)  # fmt: skip


def record_name(model_admin: Any, request: HttpRequest, obj: Any) -> str:
    """A record's name as its page titles it (the admin's get_ui_detail_title, in words: "Draft invoice", "€1,200.00
    EUR"), else str(obj)."""
    title = getattr(model_admin, "get_ui_detail_title", None)
    return " ".join(strip_tags(str(title(request, obj))).split()) if title is not None else str(obj)


def record_crumb(model_admin: Any, request: HttpRequest, obj: Any) -> Crumb:
    """The crumb of a record: its name, a link to its page when the person may view it."""
    allowed = model_admin.has_view_permission(request, obj)
    return _link(record_name(model_admin, request, obj), admin_url(model_admin, "change", obj.pk), allowed)


def parent_of(model_admin: Any, obj: Any) -> tuple[Any, Any] | None:
    """The record `obj` belongs to (the admin's `ui_parent`: a foreign key's name) and that record's admin on the same
    site; None without one."""
    name = getattr(model_admin, "ui_parent", None)
    if not name or obj is None:
        return None
    parent = getattr(obj, name, None)
    parent_admin = model_admin.admin_site._registry.get(type(parent)) if parent is not None else None
    return (parent_admin, parent) if parent_admin is not None else None


def _from_below(model_admin: Any, request: HttpRequest, obj: Any) -> list[Crumb]:
    """A record's trail seen from a page under it: its parent's trail, or its section and its list ("Product
    catalogue › Products"), then the record."""
    found = parent_of(model_admin, obj)
    if found is not None:
        trail = _from_below(found[0], request, found[1])
    else:
        trail = []
        section = section_title(model_admin)
        if section and section.casefold() != list_name(model_admin).casefold():
            trail.append(_link(section, _section_url(model_admin, request), model_admin.has_view_permission(request)))
        trail.append(_link(list_name(model_admin), list_url(model_admin, request, filters=False),
                           model_admin.has_view_permission(request)))  # fmt: skip
    return [*trail, record_crumb(model_admin, request, obj)]


def _section_url(model_admin: Any, request: HttpRequest) -> str:
    """Where a section's crumb goes: the section's first list the person may view (its first tab)."""
    section = model_admin.get_ui_section(request) if hasattr(model_admin, "get_ui_section") else None
    tabs = (section or {}).get("tabs") or ()
    return tabs[0]["href"] if tabs else list_url(model_admin, request, filters=False)


def default_trail(model_admin: Any, request: HttpRequest, obj: Any = None) -> list[Crumb]:
    """A record's ancestors (its list's crumb, or its parent's trail), or the list's crumb alone (`obj` None: the add
    page)."""
    found = parent_of(model_admin, obj)
    if found is not None:
        return _from_below(found[0], request, found[1])
    return [list_crumb(model_admin, request)]


def trail(model_admin: Any, request: HttpRequest, obj: Any = None) -> list[Crumb]:
    """The trail of the admin's page for `obj` (None: the add page): `get_ui_breadcrumbs(request, obj)` when the
    admin has it, else default_trail."""
    hook = getattr(model_admin, "get_ui_breadcrumbs", None)
    return list(hook(request, obj)) if hook is not None else default_trail(model_admin, request, obj)


def within(model_admin: Any, request: HttpRequest, obj: Any) -> list[Crumb]:
    """The trail of a page under a record (its history, its editor, a wizard, a credit note): the record's trail,
    then the record."""
    return [*trail(model_admin, request, obj), record_crumb(model_admin, request, obj)]
