"""The column chooser on every admin list (README.md "Columns").

"Columns" next to the list's search opens a list of the table's columns with a box each; the person's choice is saved
for them and this list (admin_portal.ColumnChoice) and applies on every visit, in every browser.

- The first column always stays (it opens the record), and so do the columns of `list_display_links` and
  `list_editable` (their form fields must be on the page) and columns without a heading (a button column).
- `default_hidden_columns` on an admin: columns hidden until the person chooses (a short list for a wide table).
- The theme's list (ui/admin/change_list.html) and Unfold's list (ui/portal/change_list.html, for an admin without a
  list template of its own) show the chooser; an admin with its own `change_list_template` keeps that template and
  shows all its columns, unless it says `ui_columns = True` (its template includes "ui/portal/columns.html").
  `ui_columns = False` turns the chooser off for one admin.
- Saving needs the list's view permission; only names of the admin's own columns are stored.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

from django.contrib.admin.options import IS_POPUP_VAR
from django.contrib.admin.utils import label_for_field
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseRedirect
from django.utils.http import url_has_allowed_host_and_scheme

from superapp.apps.admin_portal.ui import policy

if TYPE_CHECKING:
    from django.http import HttpRequest, HttpResponse

# The chooser's form marks its POST with this field.
COLUMNS_FIELD = "_choose_columns"
# Unfold's list page with the chooser, for an admin without a list template of its own.
PORTAL_LIST = "ui/portal/change_list.html"
DJANGO_LIST = "admin/change_list.html"


def column_key(column: Any) -> str:
    """A list_display entry's name: the field or method name, or a callable's own name."""
    return column if isinstance(column, str) else str(getattr(column, "__name__", column))


class UIColumnsMixin:
    """The column chooser on a ModelAdmin (ThemeAdminMixin mixes it in)."""

    # Columns hidden until the person chooses ("Columns"): a short default for a wide table.
    default_hidden_columns: ClassVar[tuple[str, ...]] = ()
    # None: the chooser where the list page shows it (above); True: always (the admin's own list template includes
    # ui/portal/columns.html); False: never (every column shows).
    ui_columns: ClassVar[bool | None] = None

    model: Any
    list_editable: Any

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if self.ui_columns is None:
            self.ui_columns = bool(self.ui_list or not policy.own(self, "change_list_template"))  # type: ignore[attr-defined]
        if self.ui_columns and not self.ui_list and not policy.own(self, "change_list_template"):  # type: ignore[attr-defined]
            # Unfold's list with the chooser. django-import-export draws its list template inside the one it found
            # (ie_base_change_list_template), so that one becomes ours.
            if getattr(self, "ie_base_change_list_template", None) in (None, DJANGO_LIST):
                self.ie_base_change_list_template = PORTAL_LIST
            if getattr(self, "change_list_template", None) in (None, DJANGO_LIST):
                self.change_list_template = PORTAL_LIST

    # ------------------------------------------------------------------ which columns
    def _columns_page(self) -> str:
        return str(self.model._meta.label_lower)

    def _all_columns(self, request: HttpRequest) -> list[Any]:
        return list(super().get_list_display(request))  # type: ignore[misc]

    def _fixed(self, request: HttpRequest, columns: list[Any]) -> set[str]:
        """Columns that always stay: the first, the links, the editable ones, those without a heading."""
        keys = [column_key(c) for c in columns]
        fixed = set(keys[:1])
        links = self.get_list_display_links(request, columns)  # type: ignore[attr-defined]
        fixed |= {column_key(c) for c in links or ()}
        fixed |= {column_key(c) for c in self.list_editable or ()}
        for column in columns:
            if not str(self._column_label(column)).strip():
                fixed.add(column_key(column))
        return fixed

    def _column_label(self, column: Any) -> str:
        try:
            return str(label_for_field(column, self.model, self))
        except AttributeError:
            return column_key(column)

    def _hidden(self, request: HttpRequest) -> set[str]:
        from superapp.apps.admin_portal.ui.models import ColumnChoice  # noqa: PLC0415

        user = getattr(request, "user", None)
        if not self.ui_columns or user is None or not user.is_authenticated:
            return set()
        memo: dict[str, set[str]] = request.__dict__.setdefault("_ui_hidden_columns", {})
        page = self._columns_page()
        if page not in memo:
            row = ColumnChoice.objects.filter(user_id=user.pk, page=page).values_list("hidden", flat=True).first()
            chosen = self.default_hidden_columns if row is None else row
            memo[page] = {str(name) for name in chosen or ()}
        return memo[page]

    def get_list_display(self, request: HttpRequest) -> Any:
        columns = self._all_columns(request)
        hidden = self._hidden(request)
        if not hidden:
            return columns
        fixed = self._fixed(request, columns)
        return [c for c in columns if column_key(c) in fixed or column_key(c) not in hidden]

    def column_choice(self, request: HttpRequest) -> list[tuple[str, str, bool, bool]]:
        """(name, label, shown, fixed) per column, for the chooser; columns without a heading are left out."""
        columns = self._all_columns(request)
        hidden = self._hidden(request)
        fixed = self._fixed(request, columns)
        rows = []
        for column in columns:
            key, label = column_key(column), self._column_label(column)
            if not label.strip():
                continue
            rows.append((key, label, key in fixed or key not in hidden, key in fixed))
        return rows

    def save_columns(self, request: HttpRequest) -> HttpResponse:
        """The chooser's POST: every column of this list not ticked is hidden (fixed ones never)."""
        from superapp.apps.admin_portal.ui.models import ColumnChoice  # noqa: PLC0415

        if not self.ui_columns or not self.has_view_permission(request) or not request.user.is_authenticated:  # type: ignore[attr-defined]
            raise PermissionDenied
        shown = set(request.POST.getlist("columns"))
        columns = self._all_columns(request)
        fixed = self._fixed(request, columns)
        hidden = [column_key(c) for c in columns if column_key(c) not in fixed and column_key(c) not in shown]
        ColumnChoice.objects.update_or_create(user=request.user, page=self._columns_page(), defaults={"hidden": hidden})
        request.__dict__.pop("_ui_hidden_columns", None)
        target = request.get_full_path()
        back = request.POST.get("next", "")
        if back and url_has_allowed_host_and_scheme(back, {request.get_host()}, require_https=request.is_secure()):
            target = back
        return HttpResponseRedirect(target)

    def changelist_view(self, request: HttpRequest, extra_context: dict[str, Any] | None = None) -> HttpResponse:
        if request.method == "POST" and COLUMNS_FIELD in request.POST:
            return self.save_columns(request)
        extra = dict(extra_context or {})
        if self.ui_columns and IS_POPUP_VAR not in request.GET:
            extra["column_choice"] = self.column_choice(request)
            extra["columns_field"] = COLUMNS_FIELD
        response: HttpResponse = super().changelist_view(request, extra)  # type: ignore[misc]
        return response
