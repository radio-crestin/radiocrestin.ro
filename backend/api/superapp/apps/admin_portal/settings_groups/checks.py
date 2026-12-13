"""System checks of the settings groups: they stop ``check``, ``migrate`` and every start, so the author of a group
meets a mistake on their own stack, not on a deployment.

- superapp_settings.E001: the group's ``Meta`` doesn't inherit ``SettingsGroup.Meta`` (it lost the one-row
  constraint and the view/change-only permissions).
- superapp_settings.E002: a value field has no default and isn't nullable: the row made after migrate can't be
  written.
- superapp_settings.E003: two groups share one ``settings_key``.
- superapp_settings.E004: ``secret_fields``, ``secret_destinations``, ``audit_values``, ``settings_fields`` or
  ``settings_fieldsets`` name a field the group hasn't, or ``audit_values`` names a secret.
- superapp_settings.E005: the group's key is the name of another Settings page ("personal"): its page would be out
  of reach.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.core import checks
from django.db.models import NOT_PROVIDED, CheckConstraint

if TYPE_CHECKING:
    from collections.abc import Iterable

RESERVED_KEYS = frozenset({"personal"})  # settings/personal/ is a page of its own (urls.py)


def _has_one_row_constraint(model: Any) -> bool:
    name = f"{model._meta.app_label}_{model._meta.model_name}_one_row".lower()
    return any(isinstance(c, CheckConstraint) and c.name.lower() == name for c in model._meta.constraints)


def problems(models: Iterable[Any]) -> list[checks.CheckMessage]:
    found: list[checks.CheckMessage] = []
    keys: dict[str, str] = {}
    for model in models:
        label = model._meta.label
        if not _has_one_row_constraint(model):
            found.append(
                checks.Error(
                    f"{label} is a settings group whose Meta doesn't inherit SettingsGroup.Meta.",
                    hint="Declare its Meta as `class Meta(SettingsGroup.Meta):`.",
                    obj=model,
                    id="superapp_settings.E001",
                )
            )
        for name in model.value_fields():
            field = model._meta.get_field(name)
            if field.default is NOT_PROVIDED and not field.null:
                found.append(
                    checks.Error(
                        f"{label}.{name} has no default: the group's row is made after migrate with its defaults.",
                        hint="Give the field a default (or null=True).",
                        obj=model,
                        id="superapp_settings.E002",
                    )
                )
        other = keys.setdefault(model.key(), label)
        if other != label:
            found.append(
                checks.Error(
                    f"Two settings groups are called {model.key()!r}: {other} and {label}.",
                    hint="Give one of them another settings_key.",
                    obj=model,
                    id="superapp_settings.E003",
                )
            )
        if model.key() in RESERVED_KEYS:
            found.append(
                checks.Error(
                    f"{label} is called {model.key()!r}, the name of another Settings page.",
                    hint="Give it another settings_key.",
                    obj=model,
                    id="superapp_settings.E005",
                )
            )
        fields = set(model.value_fields())
        named = {
            "secret_fields": model.secret_fields,
            "secret_destinations": [name for secret, to in model.secret_destinations.items() for name in (secret, *to)],
            "audit_values": model.audit_values,
            "settings_fields": model.settings_fields or (),
            "settings_fieldsets": [
                name for _heading, options in model.settings_fieldsets or () for name in options.get("fields", ())
            ],
        }
        for attribute, names in named.items():
            unknown = [name for name in names if name not in fields]
            if unknown:
                found.append(
                    checks.Error(
                        f"{label}.{attribute} names fields it hasn't: {', '.join(unknown)}.",
                        obj=model,
                        id="superapp_settings.E004",
                    )
                )
        secret_audited = set(model.audit_values) & set(model.secret_fields)
        if secret_audited:
            found.append(
                checks.Error(
                    f"{label}.audit_values names secret fields: {', '.join(sorted(secret_audited))}.",
                    hint="A secret's value never goes into the audit trail.",
                    obj=model,
                    id="superapp_settings.E004",
                )
            )
    return found


@checks.register()
def settings_groups_check(app_configs: Any = None, **kwargs: Any) -> list[checks.CheckMessage]:
    from .registry import settings_groups  # noqa: PLC0415

    return problems(settings_groups())
