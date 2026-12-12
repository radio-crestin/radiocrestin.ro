"""The person's own page, Settings › Personal details (settings/personal/profile/, personal_pages.py
ProfileSettingsPage), is a stack of sections in the layout of Stripe's "Personal details" (DESIGN_SYSTEM.md §15): each
a title, one grey line under it, its actions on the title's row at the right ("Edit", "+ Add passkey", "Sign out all
other sessions"), then its body: a list of label / value rows, a table with a "…" menu per row, or a template of its
own, and an optional line under it with links.

The portal's own sections (profile_sections.py): User (the name, edited in a dialog), Sign-in (the sign-in name and
the email address, read only) and Language (a select saved with the Save on its title's row). Another app adds its own
from its ``AppConfig.ready()``:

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

A section registered under a key that is taken replaces that section: an app that owns how people sign in registers
"sign-in" and stands in for the portal's read-only rows. Two apps registering one key: the later one wins.

A section that edits something gives ``form_class`` (or ``get_form``) and ``save``; the portal then answers its edit
URL (``admin:settings_profile_edit`` with the key: settings/personal/profile/<key>/edit/), validates with Django's
form and shows the change, the toast saying ``saved_message``:

- ``edit = "dialog"`` (default): "Edit" on the title's row opens the form in the portal's dialog; the dialog's Save
  re-renders the section in place. Without scripts the same URL is a page of the admin, back to the section after.
- ``edit = "inline"``: the form is the section's body (a row per field), saved with "Save" on the title's row, which
  waits disabled until a field changes; the page loads again after it.

``finish(request, form, response)`` gets the answer to change it (a cookie: Language's). ``also_refresh`` names
other parts of the page a dialog's save loads again with the section (by id: User's, the sidebar's account, whose name
it changes). Actions and menus are
``ui.pages.Action`` and ``ui.pages.MenuItem``: a link, a link that opens the dialog (``ui.containers.opens("dialog")``
in its ``attrs``) or a POST with the CSRF token (``post=True, token=get_token(request)``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, ClassVar, Literal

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
    for "Not set"), a hint under the value, a badge after it, and an action at the row's end ("Change")."""

    label: Text
    value: Any = ""
    hint: Text = ""
    info: Text = ""
    muted: bool = False
    badge: tuple[Tone, Text] | None = None
    action: Action | None = None


@dataclass(frozen=True)
class ProfileTableRow:
    """One row of a section's table: its cells (text), badges after the first cell ("Default", "Current session"), the
    "…" menu's items, and ``label``, what the menu is for ("Actions for <label>")."""

    cells: list[Any]
    label: Text = ""
    badges: list[tuple[Tone, Text]] = field(default_factory=list)
    menu: list[MenuItem] = field(default_factory=list)


@dataclass(frozen=True)
class ProfileTable:
    columns: list[Text]
    rows: list[ProfileTableRow]
    empty: Text = ""  # said instead of the table when it has no rows

    def lines(self) -> list[tuple[ProfileTableRow, list[tuple[Text, Any]]]]:
        """Each row with its cells by column: (row, [(column, cell)]), for a phone's rows that name each value."""
        return [(row, list(zip(self.columns, row.cells, strict=False))) for row in self.rows]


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


_registered: dict[str, ProfileSection] = {}


def register_profile_section(section: ProfileSection) -> None:
    """Add ``section`` to Personal details, or put it in the place of the section with its key."""
    if not getattr(section, "key", "") or not getattr(section, "title", ""):
        raise ValueError(f"{type(section).__name__} needs a key and a title.")
    _registered[section.key] = section


def unregister_profile_section(key: str) -> None:
    """Take an app's section away again (tests); the portal's own of that key comes back."""
    _registered.pop(key, None)


def all_sections() -> list[ProfileSection]:
    """Every section, the portal's own replaced by those registered under their keys, in their order."""
    from .profile_sections import BUILT_IN  # noqa: PLC0415

    found = {section.key: section for section in BUILT_IN}
    found.update(_registered)
    return sorted(found.values(), key=lambda section: (section.order, section.key))


def visible_sections(request: HttpRequest) -> list[ProfileSection]:
    """The sections ``request.user`` sees: the section's permission, then its ``is_visible``."""
    from ..ui.views import allowed  # noqa: PLC0415

    return [s for s in all_sections() if allowed(request, s.permission) and s.is_visible(request)]


def section_for(request: HttpRequest, key: str) -> ProfileSection | None:
    return next((section for section in visible_sections(request) if section.key == key), None)


def section_url(key: str) -> str:
    """Personal details at the section ``key`` (``#section-<key>``): where an app's own flow comes back to."""
    return f"{reverse('admin:settings_profile')}#section-{key}"


@dataclass
class ShownSection:
    """A section as the page draws it: everything its methods said, asked once."""

    section: ProfileSection
    actions: list[Action]
    rows: list[ProfileRow]
    table: ProfileTable | None
    note: ProfileNote | None
    context: dict[str, Any]
    form: forms.Form | None = None  # an inline section's form (bound when it came back with errors)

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

    @classmethod
    def of(cls, section: ProfileSection, request: HttpRequest, bound: forms.Form | None = None) -> ShownSection:
        from ..ui.containers import opens  # noqa: PLC0415
        from ..ui.pages import Action  # noqa: PLC0415

        actions = list(section.actions(request))
        form = None
        if section.edit == "inline":
            form = bound or section.get_form(request)
        elif section.get_form(request) is not None:
            label = _("Edit")
            attrs = {**opens("dialog"), "aria-label": str(section.get_edit_title())}
            actions.append(Action(label, href=section.edit_url(), icon="edit", attrs=attrs))
        return cls(
            section=section,
            actions=actions,
            rows=list(section.rows(request)),
            table=section.table(request),
            note=section.note(request),
            context=section.context(request),
            form=form,
        )
