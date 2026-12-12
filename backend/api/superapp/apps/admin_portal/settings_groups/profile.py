"""The person's own page, Settings › Personal details (settings/personal/profile/, personal_pages.py
ProfileSettingsPage), is a stack of sections in the layout of Stripe's "Personal details" (DESIGN_SYSTEM.md §15): each
a title (and an optional grey line under it), its actions on the title's row at the right ("Edit", "+ Add passkey",
"Sign out all other sessions"), then its body: label / value rows, a table with a "…" menu per row, or a template of
its own, and an optional line under it with links.

The portal's own sections (profile_sections.py): User (the name, edited in a dialog, and how the person signs in:
the password and the email address, read only) and Language (a select saved with the Save on its title's row).
Another app adds its own from its ``AppConfig.ready()``:

    from superapp.apps.admin_portal.settings_groups.profile import (
        ORDER, ProfileRow, ProfileSection, register_profile_section,
    )
    from superapp.apps.admin_portal.ui.pages import Action

    class PasskeysSection(ProfileSection):
        key = "passkeys"                  # its id on the page ("#section-passkeys") and in the registry
        title = _("Passkeys")
        description = _("Sign in with your fingerprint, face or screen lock.")
        order = ORDER["passkeys"]         # where it goes: the portal's places are in ORDER
        permission = None                 # as a UIPage's: a permission, several, or a callable(request)

        def is_visible(self, request): ...                      # more than the permission (default: True)
        def actions(self, request): return [Action(_("Add passkey"), url, icon="plus")]
        def rows(self, request): return [ProfileRow(_("Name"), "YubiKey")]
        def table(self, request): return ProfileTable(columns, rows, empty=_("No passkeys yet."))
        def note(self, request): return ProfileNote(_("..."), links=[Action(...)])

    register_profile_section(PasskeysSection())

A section registered under a key that is taken replaces that section. Two apps registering one key: the later one
wins. A section that stands for several, one per thing the person has (a connected account each), returns them from
``expand(request)``, each with a key of its own.

An app adds rows and title-row actions to another app's section without replacing it (``extend_profile_section``):

    extend_profile_section("user", rows=lambda request: [ProfileRow(_("Password"), DOTS, key="password", action=...)])

A row with the ``key`` of one of the section's rows takes its place (the portal's read-only "password" and "email"
of User), any other comes after them; ``actions(request)`` go on the section's title row. A section edited in the
dialog shows its rows' actions in that dialog, as buttons under its fields ("Change password", "Change email"), so
its title row has one "Edit", as Stripe's User section.

A section that edits something gives ``form_class`` (or ``get_form``) and ``save``; the portal then answers its edit
URL (``admin:settings_profile_edit`` with the key: settings/personal/profile/<key>/edit/), validates with Django's
form and shows the change, the toast saying ``saved_message``:

- ``edit = "dialog"`` (default): "Edit" on the title's row opens the form in the portal's dialog; the dialog's Save
  re-renders the section in place. Without scripts the same URL is a page of the admin, back to the section after.
- ``edit = "inline"``: the form is the section's body (a row per field), saved with "Save" on the title's row, which
  waits disabled until a field changes; the page loads again after it.

``finish(request, form, response)`` gets the answer to change it (a cookie: Language's). ``also_refresh`` names
other parts of the page a dialog's save loads again with the section (by id: User's, the sidebar's account, whose name
it changes). ``image_sources(request)`` names the https origins of the pictures a section shows (a connected
account's avatar): only Personal details lets the browser load images from them (its Content Security Policy).
Actions and menus are ``ui.pages.Action`` and ``ui.pages.MenuItem``: a link, a link that opens the dialog
(``ui.containers.opens("dialog")`` in its ``attrs``) or a POST with the CSRF token (``post=True,
token=get_token(request)``). A table's column may sort it (``ProfileColumn(label, sort="added")`` and each row's
``sort_values``): its header is a link (``?<section key>-sort=added``, ``-added`` descending).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, ClassVar, Literal
from urllib.parse import urlsplit

from django.urls import reverse
from django.utils.translation import gettext_lazy as _

if TYPE_CHECKING:
    from django import forms
    from django.http import HttpRequest, HttpResponse
    from django.utils.functional import Promise

    from ..ui.pages import Action, MenuItem, Tone
    from ..ui.views import Permission

    type Text = str | Promise

# Where the portal's sections go, and the places kept for the sections of other apps (Stripe's order).
ORDER = {
    "user": 100,
    "sign-in": 200,
    "passkeys": 300,
    "two-step": 400,
    "language": 500,
    "sessions": 600,
    "accounts": 700,
}


@dataclass(frozen=True)
class ProfileRow:
    """One row of a section's list: its label (with an (i) whose tooltip is ``info``), its value (``muted``: grey,
    for "Not set"), a hint under the value, a badge after it, and an action at the row's end ("Change"; in the
    dialog of a section edited there). ``key`` names it for an app that puts its own row in its place."""

    label: Text
    value: Any = ""
    hint: Text = ""
    info: Text = ""
    muted: bool = False
    badge: tuple[Tone, Text] | None = None
    action: Action | None = None
    key: str = ""


@dataclass(frozen=True)
class ProfileTableRow:
    """One row of a section's table: its cells (text), badges after the first cell ("Default", "Current session"), the
    "…" menu's items, ``label``, what the menu is for ("Actions for <label>"), and ``sort_values``, what a sortable
    column sorts it by (``ProfileColumn.sort`` → a value: a date, not its text)."""

    cells: list[Any]
    label: Text = ""
    badges: list[tuple[Tone, Text]] = field(default_factory=list)
    menu: list[MenuItem] = field(default_factory=list)
    sort_values: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ProfileColumn:
    """A table's column: its header, and ``sort``, the key of the rows' ``sort_values`` its header sorts them by."""

    label: Text
    sort: str = ""


@dataclass(frozen=True)
class SortedColumn:
    """A column as the page draws its header: the link that sorts by it, and how the table is sorted by it now."""

    label: Text
    url: str = ""
    sorted: Literal["", "ascending", "descending"] = ""


@dataclass(frozen=True)
class ProfileTable:
    """A section's table. ``columns``: their headers (text, or ProfileColumn for one that sorts); ``sorted_by``: the
    sort key the rows come in, ascending (``-key`` descending), as the header shows until the person picks another."""

    columns: list[Text | ProfileColumn]
    rows: list[ProfileTableRow]
    empty: Text = ""  # said instead of the table when it has no rows
    sorted_by: str = ""

    def labels(self) -> list[Text]:
        return [column.label if isinstance(column, ProfileColumn) else column for column in self.columns]

    def lines(self) -> list[tuple[ProfileTableRow, list[tuple[Text, Any]]]]:
        """Each row with its cells by column: (row, [(column, cell)]), for a phone's rows that name each value."""
        return [(row, list(zip(self.labels(), row.cells, strict=False))) for row in self.rows]

    def sorted(self, wanted: str) -> ProfileTable:
        """The table sorted by ``wanted`` (a column's sort key, ``-`` first: descending) when a column sorts by it."""
        key = wanted.removeprefix("-")
        if not key or wanted == self.sorted_by or key not in self.sort_keys():
            return self
        missing = [row for row in self.rows if row.sort_values.get(key) is None]
        present = sorted(
            (row for row in self.rows if row.sort_values.get(key) is not None),
            key=lambda row: row.sort_values[key],
            reverse=wanted.startswith("-"),
        )
        return replace(self, rows=[*present, *missing], sorted_by=wanted)

    def sort_keys(self) -> set[str]:
        return {column.sort for column in self.columns if isinstance(column, ProfileColumn) and column.sort}

    def headers(self, parameter: str, anchor: str) -> list[SortedColumn]:
        """The headers: a sortable one links to the table sorted by it (descending when it is sorted ascending now)."""
        found = []
        current = self.sorted_by.removeprefix("-")
        descending = self.sorted_by.startswith("-")
        for column in self.columns:
            if not isinstance(column, ProfileColumn) or not column.sort:
                found.append(SortedColumn(column.label if isinstance(column, ProfileColumn) else column))
                continue
            now = ("descending" if descending else "ascending") if column.sort == current else ""
            wanted = f"-{column.sort}" if now == "ascending" else column.sort
            found.append(SortedColumn(column.label, f"?{parameter}={wanted}#{anchor}", now))
        return found


@dataclass(frozen=True)
class ProfileNote:
    """The line under a section's body, with links after it ("8 of 10 recovery codes left. View codes")."""

    text: Text
    links: list[Action] = field(default_factory=list)


# The sidebar's account (ui/shell/account.html): Personal details answers an htmx request for it with it alone.
ACCOUNT_ID = "ui-account"
ACCOUNT_TEMPLATE = "ui/shell/account.html"


class ProfileSection:
    """One section of Personal details. Subclass it, set the class attributes and override what the section shows;
    every method gets the request (its user is the person whose page it is)."""

    key: ClassVar[str]
    title: ClassVar[Text]
    description: ClassVar[Text] = ""
    order: ClassVar[int] = 1000
    permission: ClassVar[Permission] = None
    # A section's own body: a template that extends nothing, with the page's context and `section` (ShownSection).
    template_name: ClassVar[str] = ""
    # Editing (see the module): a form class, how it opens, the toast after a save.
    form_class: ClassVar[type[forms.Form] | None] = None
    edit: ClassVar[Literal["dialog", "inline"]] = "dialog"
    edit_title: ClassVar[Text] = ""  # the dialog's title; default "Edit <title>"
    saved_message: ClassVar[Text] = _("Saved")
    also_refresh: ClassVar[tuple[str, ...]] = ()  # ids of the page's parts a save changes too (ACCOUNT_ID)

    def is_visible(self, request: HttpRequest) -> bool:
        return True

    def expand(self, request: HttpRequest) -> list[ProfileSection]:
        """The sections this one stands for on the page: itself, or one per thing the person has, each with a key of
        its own (a connected account's section each)."""
        return [self]

    def image_sources(self, request: HttpRequest) -> list[str]:
        """The https origins of the pictures the section shows ("https://lh3.googleusercontent.com")."""
        return []

    def actions(self, request: HttpRequest) -> list[Action]:
        """The buttons on the title's row; an editable section gets its "Edit" (dialog) or "Save" (inline) after."""
        return []

    def rows(self, request: HttpRequest) -> list[ProfileRow]:
        return []

    def table(self, request: HttpRequest) -> ProfileTable | None:
        return None

    def note(self, request: HttpRequest) -> ProfileNote | None:
        return None

    def context(self, request: HttpRequest) -> dict[str, Any]:
        """More for ``template_name``."""
        return {}

    def get_form(self, request: HttpRequest, data: Any = None) -> forms.Form | None:
        """The section's form, bound to ``data`` when it is given; None: the section edits nothing."""
        return self.form_class(data) if self.form_class else None

    def save(self, request: HttpRequest, form: forms.Form) -> None:
        """Store a valid form's values (the person's own: ``request.user``)."""
        raise NotImplementedError(f"{type(self).__name__} has a form but no save().")

    def finish(self, request: HttpRequest, form: forms.Form, response: HttpResponse) -> None:
        """Change the answer after a save (a cookie)."""

    def edit_url(self) -> str:
        return reverse("admin:settings_profile_edit", args=[self.key])

    def get_edit_title(self) -> Text:
        return self.edit_title or _("Edit %(section)s") % {"section": str(self.title).lower()}


@dataclass(frozen=True)
class ProfileExtension:
    """What an app adds to another app's section (extend_profile_section): rows, and actions for its title row."""

    rows: Callable[[HttpRequest], list[ProfileRow]] | None = None
    actions: Callable[[HttpRequest], list[Action]] | None = None
    permission: Permission = None


_registered: dict[str, ProfileSection] = {}
_extensions: dict[str, list[ProfileExtension]] = {}


def register_profile_section(section: ProfileSection) -> None:
    """Add ``section`` to Personal details, or put it in the place of the section with its key."""
    if not getattr(section, "key", "") or not getattr(section, "title", ""):
        raise ValueError(f"{type(section).__name__} needs a key and a title.")
    _registered[section.key] = section


def unregister_profile_section(key: str) -> None:
    """Take an app's section away again (tests); the portal's own of that key comes back."""
    _registered.pop(key, None)


def extend_profile_section(
    key: str,
    *,
    rows: Callable[[HttpRequest], list[ProfileRow]] | None = None,
    actions: Callable[[HttpRequest], list[Action]] | None = None,
    permission: Permission = None,
) -> ProfileExtension:
    """Add rows (a row with the key of one of the section's own takes its place) and title-row actions to the section
    ``key``, whichever app's it is, for whoever holds ``permission``. The same extension added twice counts once."""
    if rows is None and actions is None:
        raise ValueError("An extension of a section gives rows, actions or both.")
    extension = ProfileExtension(rows=rows, actions=actions, permission=permission)
    found = _extensions.setdefault(key, [])
    if extension not in found:
        found.append(extension)
    return extension


def unextend_profile_section(key: str, extension: ProfileExtension) -> None:
    """Take an extension away again (tests)."""
    if extension in _extensions.get(key, []):
        _extensions[key].remove(extension)


def extensions_of(section: ProfileSection, request: HttpRequest) -> list[ProfileExtension]:
    from ..ui.views import allowed  # noqa: PLC0415

    return [found for found in _extensions.get(section.key, []) if allowed(request, found.permission)]


def section_rows(section: ProfileSection, request: HttpRequest) -> list[ProfileRow]:
    """The section's rows with its extensions': a row whose key the section has takes that row's place, the others
    come after, in the order the apps added them."""
    rows = list(section.rows(request))
    for extension in extensions_of(section, request):
        for row in extension.rows(request) if extension.rows else []:
            at = next((i for i, own in enumerate(rows) if row.key and own.key == row.key), None)
            if at is None:
                rows.append(row)
            else:
                rows[at] = row
    return rows


def section_actions(section: ProfileSection, request: HttpRequest) -> list[Action]:
    """The section's title-row actions with its extensions' before them."""
    found = []
    for extension in extensions_of(section, request):
        found += list(extension.actions(request)) if extension.actions else []
    return [*found, *section.actions(request)]


def edited_in_dialog(section: ProfileSection, request: HttpRequest) -> bool:
    return section.edit == "dialog" and section.get_form(request) is not None


def dialog_actions(section: ProfileSection, request: HttpRequest) -> list[Action]:
    """What a section edited in the dialog offers there under its fields: its rows' actions."""
    if not edited_in_dialog(section, request):
        return []
    return [row.action for row in section_rows(section, request) if row.action is not None]


def all_sections() -> list[ProfileSection]:
    """Every section, the portal's own replaced by those registered under their keys, in their order."""
    from .profile_sections import BUILT_IN  # noqa: PLC0415

    found = {section.key: section for section in BUILT_IN}
    found.update(_registered)
    return sorted(found.values(), key=lambda section: (section.order, section.key))


def visible_sections(request: HttpRequest) -> list[ProfileSection]:
    """The sections ``request.user`` sees: the section's permission, then its ``is_visible``, each expanded into the
    sections it stands for."""
    from ..ui.views import allowed  # noqa: PLC0415

    found = []
    for section in all_sections():
        if allowed(request, section.permission) and section.is_visible(request):
            found += section.expand(request)
    return found


def image_sources(sections: list[ProfileSection], request: HttpRequest) -> list[str]:
    """The https origins (scheme and host, no path) the sections' pictures load from."""
    found = []
    for section in sections:
        for url in section.image_sources(request):
            parts = urlsplit(url)
            if parts.scheme == "https" and parts.hostname:
                origin = f"https://{parts.netloc}"
                if origin not in found:
                    found.append(origin)
    return found


def section_for(request: HttpRequest, key: str) -> ProfileSection | None:
    return next((section for section in visible_sections(request) if section.key == key), None)


def section_url(key: str) -> str:
    """Personal details at the section ``key`` (``#section-<key>``): where an app's own flow comes back to."""
    return f"{reverse('admin:settings_profile')}#section-{key}"


@dataclass
class ShownSection:
    """A section as the page draws it: everything its methods (and its extensions) said, asked once."""

    section: ProfileSection
    actions: list[Action]
    rows: list[ProfileRow]
    table: ProfileTable | None
    note: ProfileNote | None
    context: dict[str, Any]
    form: forms.Form | None = None  # an inline section's form (bound when it came back with errors)
    headers: list[SortedColumn] = field(default_factory=list)  # the table's

    @property
    def key(self) -> str:
        return self.section.key

    @property
    def id(self) -> str:
        return f"section-{self.key}"

    @property
    def inline(self) -> bool:
        return self.form is not None

    @property
    def failed(self) -> bool:
        return bool(self.form is not None and self.form.is_bound and self.form.errors)

    @property
    def sort_parameter(self) -> str:
        return f"{self.key}-sort"

    @classmethod
    def of(cls, section: ProfileSection, request: HttpRequest, bound: forms.Form | None = None) -> ShownSection:
        from ..ui.containers import opens  # noqa: PLC0415
        from ..ui.pages import Action  # noqa: PLC0415

        actions = section_actions(section, request)
        rows = section_rows(section, request)
        form = None
        if section.edit == "inline":
            form = bound or section.get_form(request)
        elif edited_in_dialog(section, request):
            label = _("Edit")
            attrs = {**opens("dialog"), "aria-label": str(section.get_edit_title())}
            actions.append(Action(label, href=section.edit_url(), icon="edit", attrs=attrs))
            rows = [replace(row, action=None) for row in rows]  # their actions are in the dialog
        shown = cls(
            section=section,
            actions=actions,
            rows=rows,
            table=section.table(request),
            note=section.note(request),
            context=section.context(request),
            form=form,
        )
        if shown.table is not None:
            shown.table = shown.table.sorted(request.GET.get(shown.sort_parameter, ""))
            shown.headers = shown.table.headers(shown.sort_parameter, shown.id)
        return shown
