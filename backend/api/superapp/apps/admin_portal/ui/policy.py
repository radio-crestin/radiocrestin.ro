"""Which of the theme's pages an admin gets (ui/model_admin.py).

Every SuperAppModelAdmin gets the theme's list, record page and add dialog unless the admin says `ui_list` /
`ui_detail` / `ui_add_dialog = False`. An admin left on "auto" (None, the default) also keeps
Unfold's own page where the theme's could lose something it set up:

- a template of its own (`change_list_template`, `change_form_template`, `add_form_template`) set by the project's
  class, not by a library's (django-import-export's list template is the library's);
- a sortable list or inline (`ordering_field`) and horizontal filters: the theme's pages have no drag handles or
  filter row (Unfold's draw them, without eval: themes/base/template_overrides/, themes/base/js/csp.js);
- conditional fields (Unfold's `conditional_fields`): expressions of the project's own, which Alpine's CSP build runs
  on Unfold's form, so they must be ones it parses (comparisons, `&&`, `||`, no globals); the build's lint reads
  templates only, so nothing checks these before a page runs them;
- an add page of its own (`add_view`).

Import and export open as dialogs over the theme's list (`ui_exchange_dialogs`); an
admin on Unfold's list, or with an import or export template of its own, keeps django-import-export's pages.
"""

from __future__ import annotations

from typing import Any

# Modules whose classes set templates that are no project's own.
LIBRARIES = (
    "django.",
    "unfold.",
    "import_export.",
    "admin_confirm.",
    "massadmin.",
    "superapp.apps.admin_portal.",
)


def own(admin: Any, attribute: str) -> bool:
    """Whether the project's class (not the theme's, Django's or a library's) sets `attribute` on the admin."""
    for klass in type(admin).__mro__:
        if attribute in vars(klass):
            return not klass.__module__.startswith(LIBRARIES)
    return False


def _sortable_inlines(admin: Any) -> bool:
    return any(getattr(inline, "ordering_field", None) for inline in getattr(admin, "inlines", ()) or ())


def _horizontal_filters(admin: Any) -> bool:
    options = getattr(admin, "list_filter_options", None) or {}
    return bool(isinstance(options, dict) and options.get("horizontal"))


def wants_list(admin: Any) -> bool:
    return not (
        own(admin, "change_list_template") or getattr(admin, "ordering_field", None) or _horizontal_filters(admin)
    )


def wants_detail(admin: Any) -> bool:
    return not (
        own(admin, "change_form_template") or _sortable_inlines(admin) or getattr(admin, "conditional_fields", None)
    )


def wants_add_dialog(admin: Any) -> bool:
    return not (own(admin, "add_form_template") or own(admin, "add_view") or _sortable_inlines(admin))


def wants_exchange(admin: Any) -> bool:
    """Import and export in the theme's dialogs and pages: only on the theme's list (`ui_list`, resolved first)."""
    if not getattr(admin, "ui_list", False):
        return False
    return not (own(admin, "import_template_name") or own(admin, "export_template_name"))


def form_scripts(form: Any) -> bool:
    """Whether a form's widgets bring scripts of their own: such a form can't be swapped in by htmx (it runs no
    scripts from swapped HTML), so it opens as a page and a card's Save reloads the page."""
    media = getattr(form, "media", None)
    return bool(getattr(media, "_js", None))
