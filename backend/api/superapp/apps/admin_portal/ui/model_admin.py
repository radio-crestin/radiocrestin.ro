"""The theme on an admin: what SuperAppModelAdmin mixes in.

- the theme's list, record page and add form (ui/admin.py), each on unless the admin needs Unfold's own page
  (ui/policy.py);
- add, edit, delete and archive in a drawer or a dialog over the page (ui/containers.py);
- the searchable selector for every choice, foreign-key and many-to-many field (UIComboMixin);
- short messages after a save (UIMessagesMixin);
- an empty table says what to do first: the admin's ``empty_state`` text, else "No <things> yet." with the add
  button; with a search or filter on, "Nothing matches" with "Clear filters";
- a Save writes only what the person changed, and two Saves of one record take turns (seen.py);
- "Columns" next to the search: each person picks the list's columns, remembered for them (ui/columns.py,
  `default_hidden_columns`, `ui_columns`);
- documents (`ui_editor = "document"`) are created and edited on the full-page editor with a live preview and a
  review (ui/editor.py); status changes with a consequence run as drawer wizards (`ui_wizards`, ui/wizard.py).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

from django.utils.text import capfirst

from superapp.apps.admin_portal.ui import policy
from superapp.apps.admin_portal.ui.admin import (
    UIAddDialogMixin,
    UIChangeListMixin,
    UIComboMixin,
    UIDetailMixin,
    UIMessagesMixin,
)
from superapp.apps.admin_portal.ui.columns import UIColumnsMixin
from superapp.apps.admin_portal.ui.containers import UIContainersMixin
from superapp.apps.admin_portal.ui.editor import UIEditorMixin
from superapp.apps.admin_portal.ui.seen import SEEN_FIELD, lock_row, seen_form
from superapp.apps.admin_portal.ui.wizard import UIWizardMixin

if TYPE_CHECKING:
    from django.http import HttpRequest, HttpResponse


class ThemeAdminMixin(
    UIEditorMixin, UIWizardMixin, UIContainersMixin, UIColumnsMixin, UIMessagesMixin, UIChangeListMixin,
    UIDetailMixin, UIAddDialogMixin, UIComboMixin,
):
    """The theme's pages and behaviour on a ModelAdmin (mixed in before unfold's ModelAdmin)."""

    # An empty table's text (what to do first); "" = "No <things> yet."
    empty_state: ClassVar[Any] = ""
    # False: a Save writes the whole form as Django does (seen.py off for this admin).
    ui_seen: ClassVar[bool] = True

    def empty_open(self, request: HttpRequest) -> tuple[str, str] | None:
        """For a list that opens on its open items: (what to say when none is open, the URL of all items) while
        that view is shown, so an empty view never looks like no history ("No open orders. Show all (12)")."""
        return None

    def changelist_view(self, request: HttpRequest, extra_context: dict[str, Any] | None = None) -> HttpResponse:
        extra = dict(extra_context or {})
        if self.ui_list:
            extra["empty_state"] = self.empty_state
            found = self.empty_open(request)
            if found is not None:  # counted only when the view is empty (the template asks)
                extra["empty_open"] = {
                    "message": found[0],
                    "url": found[1],
                    "count": lambda: self.get_queryset(request).count(),  # type: ignore[attr-defined]
                }
            # "Orders", not Django's "Select order to change".
            extra.setdefault("title", capfirst(self.model._meta.verbose_name_plural))
        response: HttpResponse = super().changelist_view(request, extra)
        return response

    def _ui_seen_on(self) -> bool:
        return bool(self.ui_seen)

    def get_form(self, request: HttpRequest, obj: Any = None, change: bool = False, **kwargs: Any) -> Any:
        """A record's form writes only what the person changed (seen.py)."""
        form = super().get_form(request, obj, change=change, **kwargs)  # type: ignore[misc]
        if change and obj is not None and self._ui_seen_on():
            return seen_form(form)
        return form

    def get_object(self, request: HttpRequest, object_id: str, from_field: Any = None) -> Any:
        """On a Save (a POST inside the change view's transaction) the row is locked before it is read, however the
        request names the record (its key, or the `_to_field` Django checked): two Saves of one record take turns,
        each sees the other's result. Only where the Save is the generic one (`_saves_itself`)."""
        if request.method == "POST" and self._ui_seen_on() and not self._saves_itself():
            lock_row(self.model, object_id, from_field)
        return super().get_object(request, object_id, from_field)

    def _saves_itself(self) -> bool:
        """The admin's own `save_model` (a service saves the record) keeps that service's locks in its own order:
        a row locked here before such a service took its own locks could deadlock with it. What such a Save
        writes is still only what the person changed (seen.py)."""
        return policy.own(self, "save_model")

    def render_change_form(self, request: HttpRequest, context: dict[str, Any], *args: Any, **kwargs: Any) -> Any:
        """What the page shows, for its Save (`ui_seen`, seen.py)."""
        adminform = context.get("adminform")
        token = getattr(getattr(adminform, "form", None), "ui_seen_token", None)
        context["ui_seen"] = token() if callable(token) else ""
        context["ui_seen_field"] = SEEN_FIELD
        return super().render_change_form(request, context, *args, **kwargs)
