"""Every settings group of the installed apps: the one walk over them."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .models import SettingsGroup


def settings_groups() -> list[type[SettingsGroup]]:
    """Each installed model that is a settings group, in the order the Settings page lists them."""
    from django.apps import apps  # noqa: PLC0415

    from .models import SettingsGroup  # noqa: PLC0415

    found = [model for model in apps.get_models() if issubclass(model, SettingsGroup)]
    return sorted(
        found,
        key=lambda model: (
            model.settings_section_order,
            str(model.settings_section),
            model.settings_order,
            model.key(),
        ),
    )


def group_by_key(key: str) -> type[SettingsGroup] | None:
    for model in settings_groups():
        if model.key() == key:
            return model
    return None


def visible_groups(user: Any) -> list[type[SettingsGroup]]:
    """The groups the Settings page shows to ``user``."""
    return [model for model in settings_groups() if model.is_shown() and model.may_view(user)]


def may_view_settings(request: Any) -> bool:
    """The sidebar item's permission: the user may see at least one group."""
    user = getattr(request, "user", None)
    return bool(user is not None and user.is_authenticated and user.is_staff and visible_groups(user))
