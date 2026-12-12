"""The keyboard shortcuts drawer (DESIGN_SYSTEM.md §7): "?" opens <admin>/ui/shortcuts/ (admin:ui_shortcuts) in R1's
small drawer (385 px: ui/containers.py), a page of its own without JavaScript. It lists the Application keys, the "g"
chords to the sidebar's pages, the "c" chords of the Create menu and the search's keys, with the person's switch
("Enable keyboard shortcuts", UserPreference.shortcuts; off, only "?" and Cmd/Ctrl+K answer). shell.js runs the keys
and chords from the map every page carries (unfold/helpers/shortcuts.html), so the drawer needn't be open.
"""

from __future__ import annotations

from typing import Any

from django.utils.translation import gettext_lazy as _

from .containers import container_of
from .views import UIPage


class ShortcutsPage(UIPage):
    title = _("Keyboard shortcuts")
    permission = None  # any signed-in staff member
    template_name = "ui/shell/shortcuts_page.html"

    def get_template_names(self) -> list[str]:
        return ["ui/shell/shortcuts.html"] if container_of(self.request) else [self.template_name]

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["container"] = bool(container_of(self.request))
        return context

