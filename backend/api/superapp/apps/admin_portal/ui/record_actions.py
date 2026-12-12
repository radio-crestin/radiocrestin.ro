"""A record's actions: what its page header and its list row's "…" menu offer (themes/dashboard/DESIGN_SYSTEM.md §8
Detail, §9 "Object actions"; ui/model_admin.py).

    ModelAdmin.get_object_actions(request, obj) -> list[ObjectAction]

The default list (`default_object_actions`): the admin's Unfold `actions_detail` (its `actions_row` when it has no
detail actions), "Edit <name>" (the change form in the drawer), "Duplicate <name>" (with `ui_duplicate` and a
`<app>_<model>_duplicate` URL; "Edit" goes in the menu with `ui_edit_action = "menu"` and away with False), "Archive <name>" / "Unarchive <name>" (with `ui_archive_field`: ui/containers.py's
`<app>_<model>_archive` dialog), "View history" and "Delete <name>" (on the record page disabled, with the reason,
while other records keep it: containers.delete_blocked): each only for whoever may do it. An admin overrides the method to make the list
depend on the record's state (Refund when succeeded, Capture / Cancel when uncaptured), usually starting from
`super().get_object_actions(request, obj)`.

The header (`header_actions`) shows up to three buttons, the primary one first: the actions without a `group` that
aren't destructive, in their order. The rest go in "More actions": the buttons that didn't fit, then each group under
its heading, then the destructive ones last, in red. The row menu (`row_menu`, `{% object_actions_menu obj %}`) lists
the same actions after "Open", then "Copy ID", destructive last. A disabled action (`disabled_reason`) keeps its place
and says why in a tooltip.

`container` says where the action opens: "drawer" and "dialog" are links the containers open over the page
(`data-ui-drawer`, `data-ui-dialog`; a normal page without JavaScript), "page" a plain link, "post" a button that
POSTs to the URL with the CSRF token (an action that changes something at once).
"""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

from django.urls import NoReverseMatch, reverse
from django.utils.text import capfirst
from django.utils.translation import gettext as _

if TYPE_CHECKING:
    from django.http import HttpRequest
    from django.utils.functional import Promise

    type Text = str | Promise

Kind = Literal["primary", "secondary", "danger"]
Container = Literal["drawer", "dialog", "page", "post"]
KINDS = ("primary", "secondary", "danger")
CONTAINERS = ("drawer", "dialog", "page", "post")
# Buttons the header shows; the rest wait in "More actions".
HEADER_BUTTONS = 3


@dataclass(frozen=True)
class ObjectAction:
    """One thing a person can do to a record ("Refund payment"), and where it opens."""

    label: Text
    url: str
    kind: Kind = "secondary"
    container: Container = "page"
    # Its heading in "More actions" ("Change status"); None: a header button while there is room.
    group: Text | None = None
    # Why it can't be done now ("Add a payment method first."): shown disabled, with this as its tooltip.
    disabled_reason: Text | None = None
    # Its key ("E"), shown on the button and in the menu; the record page runs it.
    shortcut: str | None = None
    # One line under its label in the menu ("Change the memo, the footer or the payment methods.").
    description: Text | None = None
    icon: str = ""
    # A dialog's size: "sm" (368 px) for a short confirmation.
    size: str = ""
    # More attributes for its link or button (data-*, aria-*), rendered escaped.
    attrs: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"ObjectAction.kind must be one of {KINDS}, not {self.kind!r}.")
        if self.container not in CONTAINERS:
            raise ValueError(f"ObjectAction.container must be one of {CONTAINERS}, not {self.container!r}.")

    @property
    def disabled(self) -> bool:
        return bool(self.disabled_reason)

    @property
    def danger(self) -> bool:
        return self.kind == "danger"

    @property
    def post(self) -> bool:
        return self.container == "post"

    @property
    def link_attrs(self) -> dict[str, str]:
        """The attributes that open it in its container (and its own)."""
        found = dict(self.attrs)
        if self.container == "drawer":
            found["data-ui-drawer"] = ""
        elif self.container == "dialog":
            found["data-ui-dialog"] = ""
            if self.size:
                found["data-ui-size"] = self.size
        if self.shortcut:
            found["data-ui-shortcut"] = self.shortcut.lower()
            found["aria-keyshortcuts"] = self.shortcut.upper()
        found["data-no-prefetch"] = ""  # never prerendered on hover: its page may change something
        return found


@dataclass(frozen=True)
class MenuSection:
    """A part of "More actions" or of the row menu: an optional heading, then its actions."""

    heading: Text | None
    actions: list[ObjectAction]


@dataclass(frozen=True)
class HeaderActions:
    buttons: list[ObjectAction]
    menu: list[MenuSection]

    def __bool__(self) -> bool:
        return bool(self.buttons or self.menu)

    @property
    def phone_primary(self) -> ObjectAction | None:
        """The phone's bottom bar: the first button that can be done now, wide. A disabled one never leads (a tap
        can't show its reason: a tooltip needs a pointer); None when none can, and the bar is "…" alone."""
        return next((action for action in self.buttons if not action.disabled), None)

    @property
    def phone_menu(self) -> list[MenuSection]:
        """The phone's "…": the other buttons in their order (one that can't be done now with its reason under its
        label), then "More actions"."""
        lead = self.phone_primary
        rest = [action for action in self.buttons if action is not lead]
        return [MenuSection(None, rest), *self.menu] if rest else self.menu


def admin_url(model_admin: Any, name: str, *args: Any) -> str:
    """The URL of one of the admin's views (`change`, `history`, ...) on its own site, or ""."""
    opts = model_admin.model._meta
    try:
        return reverse(f"{model_admin.admin_site.name}:{opts.app_label}_{opts.model_name}_{name}", args=args)
    except NoReverseMatch:
        return ""


def edit_url(model_admin: Any, obj: Any, fieldset: str | None = None) -> str:
    """The record's change form: all of it ("Edit <name>": `?_edit=1`) or one fieldset (`?_fieldset=<slug>`). The
    containers load it as a fragment; without JavaScript it is Unfold's form as a page."""
    from django.utils.http import urlencode  # noqa: PLC0415

    url = admin_url(model_admin, "change", obj.pk)
    if not url:
        return ""
    return f"{url}?{urlencode({'_fieldset': fieldset} if fieldset else {'_edit': '1'})}"


def _unfold_actions(model_admin: Any, request: HttpRequest, obj: Any) -> list[ObjectAction]:
    """The admin's Unfold detail actions (its row actions when it has none) as ObjectActions."""
    from unfold.enums import ActionVariant  # noqa: PLC0415

    from ..utils.post_actions import runs_on_post  # noqa: PLC0415

    provided = getattr(model_admin, "actions_detail", None) or ()
    row = not provided and bool(getattr(model_admin, "actions_row", None))
    if row:
        provided = model_admin.actions_row
    if not provided or not hasattr(model_admin, "_get_actions_navigation"):
        return []
    _remember(request, model_admin, obj)  # unfold's permission checks look the record up: no query again
    # As text, as the record page has it from its URL: Unfold links an action to its record (and checks the action's
    # permission on it) only when the id is truthy, and a record's pk may be 0.
    object_id = str(obj.pk)
    allowed = model_admin.get_actions_row(request) if row else model_admin.get_actions_detail(request, object_id)
    navigation = model_admin._get_actions_navigation(provided, allowed, object_id)
    site = model_admin.admin_site.name
    posted = {reverse(f"{site}:{a.action_name}", args=(object_id,)) for a in allowed if runs_on_post(a.method)}
    danger_names = set(getattr(model_admin, "ui_danger_actions", ()) or ())

    def convert(item: dict[str, Any], group: dict[str, Any] | None) -> ObjectAction:
        path = str(item["path"])
        danger = (
            item.get("variant") == ActionVariant.DANGER
            or (group is not None and group.get("variant") == ActionVariant.DANGER)
            or any(path.rstrip("/").endswith("/" + name) for name in danger_names)
        )
        kind: Kind = "danger" if danger else "primary" if item.get("variant") == ActionVariant.PRIMARY else "secondary"
        container: Container = "dialog" if item.get("dialog") else "post" if path in posted else "page"
        attrs = {str(k): str(v) for k, v in (item.get("attrs") or {}).items()}
        return ObjectAction(
            item["title"], path, kind=kind, container=container, icon=item.get("icon") or "", attrs=attrs,
            group=group["title"] if group is not None else None,
        )  # fmt: skip

    actions: list[ObjectAction] = []
    for entry in navigation:
        if "items" in entry:
            actions.extend(convert(item, entry) for item in entry["items"])
        else:
            actions.append(convert(entry, None))
    return actions


def _remember(request: HttpRequest, model_admin: Any, obj: Any) -> None:
    """The admin's get_object finds the record without a query (UIChangeListMixin.get_object)."""
    known = getattr(request, "_ui_objects", None)
    if known is None:
        known = request._ui_objects = {}  # type: ignore[attr-defined]
    known[(model_admin.model, str(obj.pk), None)] = obj


# True while a list row's menu is built: Delete's "why not" (a walk of the related records) is left to its dialog.
_IN_ROW_MENU: ContextVar[bool] = ContextVar("ui_in_row_menu", default=False)


def default_object_actions(model_admin: Any, request: HttpRequest, obj: Any) -> list[ObjectAction]:
    """The admin's actions, Edit, Duplicate, Archive / Unarchive, View history and Delete, each for whoever may do it.
    Delete is disabled, with the reason, when other records keep the record (containers.delete_blocked; on the
    record page only, never per list row)."""
    from . import containers  # noqa: PLC0415
    name = str(model_admin.model._meta.verbose_name)
    record_group = _("Actions")
    actions = _unfold_actions(model_admin, request, obj)
    placed = getattr(model_admin, "ui_edit_action", True)
    if placed and model_admin.has_change_permission(request, obj) and (url := edit_url(model_admin, obj)):
        rows = containers.form_rows(model_admin, request, obj)  # its skeleton while it loads
        actions.append(ObjectAction(capfirst(_("Edit %(name)s") % {"name": name}), url, container="drawer",
                                    icon="edit", shortcut="E", group=record_group if placed == "menu" else None,
                                    attrs={"data-ui-rows": str(rows)} if rows else {}))  # fmt: skip
    if getattr(model_admin, "ui_duplicate", False) and model_admin.has_add_permission(request):
        if url := admin_url(model_admin, "duplicate", obj.pk):
            actions.append(ObjectAction(capfirst(_("Duplicate %(name)s") % {"name": name}), url, container="post",
                                        icon="copy", group=record_group))  # fmt: skip
    archive = containers.archive_field(model_admin)
    if archive and model_admin.has_change_permission(request, obj):
        if url := admin_url(model_admin, "archive", obj.pk):
            archived = containers.is_archived(obj, archive)
            verb = _("Unarchive %(name)s") if archived else _("Archive %(name)s")
            question = _("Unarchive %(kind)s %(name)s?") if archived else _("Archive %(kind)s %(name)s?")
            says = _("It can be used again, as before it was archived.") if archived else (
                getattr(model_admin, "ui_archive_text", None)
                or _("It stays in your records, marked as no longer in use. You can unarchive it at any time."))
            actions.append(ObjectAction(capfirst(verb % {"name": name}), url, container="dialog", size="sm",
                                        icon="box", group=record_group, attrs=_asks(question, says, name, obj)))  # fmt: skip
    if url := admin_url(model_admin, "history", obj.pk):
        label = getattr(model_admin, "ui_history_label", None) or _("View history")
        actions.append(ObjectAction(str(label), url, icon="history", group=record_group))
    if model_admin.has_delete_permission(request, obj) and (url := admin_url(model_admin, "delete", obj.pk)):
        blocked = "" if _IN_ROW_MENU.get() else containers.delete_blocked(model_admin, request, obj)
        confirm = _asks(_("Delete %(kind)s %(name)s?"), _("This can't be undone."), name, obj)
        actions.append(ObjectAction(capfirst(_("Delete %(name)s") % {"name": name}), url, kind="danger",
                                    container="dialog", size="sm", icon="trash", disabled_reason=blocked or None,
                                    attrs=confirm))  # fmt: skip
    return actions


def _asks(question: Text, text: Text, kind: str, obj: Any) -> dict[str, str]:
    """A confirmation's title and text while it loads (containers.js), as its dialog says them: the record named and
    the text's lines, so its skeleton is as tall as the dialog will be."""
    from .containers import text_rows  # noqa: PLC0415

    return {"data-ui-title": str(question % {"kind": kind, "name": obj}), "data-ui-rows": text_rows(text)}


def object_actions(model_admin: Any, request: HttpRequest, obj: Any) -> list[ObjectAction]:
    """The record's actions as its admin gives them (`get_object_actions`, else the default list)."""
    method = getattr(model_admin, "get_object_actions", None)
    found = method(request, obj) if method is not None else default_object_actions(model_admin, request, obj)
    return list(found or [])


def _sections(actions: list[ObjectAction], first: list[ObjectAction]) -> list[MenuSection]:
    """`first` (no heading), each group under its heading (in the order met), then the destructive ones."""
    sections = [MenuSection(None, first)] if first else []
    groups: dict[str, MenuSection] = {}
    for action in actions:
        if action.danger or action.group is None:
            continue
        key = str(action.group)
        if key not in groups:
            groups[key] = MenuSection(action.group, [])
            sections.append(groups[key])
        groups[key].actions.append(action)
    destructive = [action for action in actions if action.danger]
    if destructive:
        sections.append(MenuSection(None, destructive))
    return sections


def header_actions(actions: list[ObjectAction]) -> HeaderActions:
    """Up to three buttons (the primary one first: ungrouped, not destructive) and "More actions" for the rest."""
    candidates = [action for action in actions if action.group is None and not action.danger]
    candidates.sort(key=lambda action: action.kind != "primary")  # stable: their order otherwise
    buttons, overflow = candidates[:HEADER_BUTTONS], candidates[HEADER_BUTTONS:]
    return HeaderActions(buttons, _sections(actions, overflow))


def row_menu(model_admin: Any, request: HttpRequest, obj: Any) -> list[MenuSection]:
    """A list row's "…" menu from the same actions: Open, the actions (grouped), Copy ID, destructive last.
    `ui_row_menu = False` turns it off."""
    if not getattr(model_admin, "ui_row_menu", True):
        return []
    token = _IN_ROW_MENU.set(True)
    try:
        actions = object_actions(model_admin, request, obj)
    finally:
        _IN_ROW_MENU.reset(token)
    opened = admin_url(model_admin, "change", obj.pk)
    top = [ObjectAction(_("Open"), opened, icon="arrow")] if opened else []
    top += [action for action in actions if action.group is None and not action.danger]
    sections = _sections(actions, top)
    copy = ObjectAction(_("Copy ID"), "", icon="clipboard", description=str(obj.pk),
                        attrs={"data-copy": str(obj.pk), "data-copied": _("Copied")})  # fmt: skip
    at = len(sections) - 1 if sections and sections[-1].actions[0].danger else len(sections)
    sections.insert(at, MenuSection(None, [copy]))
    return sections
