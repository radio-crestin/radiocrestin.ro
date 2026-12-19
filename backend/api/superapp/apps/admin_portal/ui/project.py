"""The project's name in texts: ``SUPERAPP_SITE_NAME``, else unfold's ``SITE_HEADER``, else "SuperApp". No second
name setting. Read from the settings only, never the database: the admin's own pages show the name set in
Settings > General over it (``site_header``, settings_groups/general.py ``SiteName``).

    from superapp.apps.admin_portal.ui import project

    _("Signed in to %(project)s") % {"project": project.name()}   # a text: a placeholder
    {{ project_name }}                                             # a template (context processor)

``lazy_text`` fills the name into a lazy text made at import (a choice, a page title) when it is shown.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.conf import settings
from django.utils.functional import lazy

if TYPE_CHECKING:
    from django.http import HttpRequest

DEFAULT_NAME = "SuperApp"


def name() -> str:
    """The project's name, as people read it."""
    named = getattr(settings, "SUPERAPP_SITE_NAME", "") or (getattr(settings, "UNFOLD", None) or {}).get(
        "SITE_HEADER", ""
    )
    return str(named or DEFAULT_NAME)


def lazy_name() -> Any:
    """The project's name, read when shown (for a value made at import)."""
    return lazy(name, str)()


def lazy_text(text: Any) -> Any:
    """A lazy text (gettext_lazy) with ``%(project)s``, filled when it is shown."""
    return lazy(lambda: str(text) % {"project": name()}, str)()


def context(request: HttpRequest) -> dict[str, str]:
    """``{{ project_name }}`` in every template."""
    return {"project_name": name()}
