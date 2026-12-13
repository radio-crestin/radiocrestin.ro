"""What happens when someone saves a settings group on the Settings page.

The page hands every change to the handler named in ``SUPERAPP_SETTINGS_CHANGES`` (an import path of a class).
The default, ``DirectChanges``, applies it at once. A project that wants a second person to approve settings plugs in
its own handler: ``submit()`` stores the change for approval and answers "waiting"; when someone approves it, the
approval code calls ``apply_change()``, which saves, audits and runs the group's ``applied()`` exactly like a direct
change. ``state()`` lets the page say so next to the group (e.g. "Waiting for approval").

    class ApprovedChanges(DirectChanges):
        def submit(self, change):
            request = ChangeRequest.objects.create(group=change.group.key(), values=change.new_values(), ...)
            return Outcome(applied=False, message=_("Sent for approval as #%(id)s.") % {"id": request.pk})

        def state(self, request, group):
            return _("Waiting for approval") if ChangeRequest.objects.open_for(group.key()).exists() else ""
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cache
from typing import TYPE_CHECKING, Any

from django.conf import settings
from django.db import transaction
from django.utils.module_loading import import_string
from django.utils.translation import gettext as _

from ..package import here

if TYPE_CHECKING:
    from .models import SettingsGroup

DEFAULT_HANDLER = here(".settings_groups.changes.DirectChanges")
AUDIT_ACTION = "settings.changed"


@dataclass
class SettingsChange:
    """A change of one group: the group as it was and as it would be."""

    group: type[SettingsGroup]
    before: SettingsGroup
    after: SettingsGroup
    changed: list[str]  # field names whose value differs
    request: Any = None

    def new_values(self) -> dict[str, Any]:
        """The changed fields' new values (secrets included: keep them server side)."""
        return {name: getattr(self.after, name) for name in self.changed}


@dataclass
class Outcome:
    applied: bool
    message: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


def _shown(value: Any) -> Any:
    """A value as the audit entry keeps it (JSON)."""
    if isinstance(value, list | tuple):
        return [str(item) for item in value]
    if value is None or isinstance(value, bool | int | float):
        return value
    return str(value)


def audit_details(change: SettingsChange) -> dict[str, Any]:
    """The audit entry's details: the changed fields' labels, and old and new values only of ``audit_values``."""
    group = change.group
    details: dict[str, Any] = {
        "group": group.key(),
        "fields": [str(group._meta.get_field(name).verbose_name) for name in change.changed],
    }
    shown = [name for name in change.changed if name in group.audit_values and name not in group.secret_fields]
    if shown:
        details["values"] = {
            name: {
                "from": _shown(getattr(change.before, name)),
                "to": _shown(getattr(change.after, name)),
            }
            for name in shown
        }
    return details


def apply_change(change: SettingsChange) -> SettingsGroup:
    """Save the group's new values, record the audit entry and run the group's ``applied()``.

    The one place a settings change is written: the direct handler and an approval step both end here.
    """
    from ..audit import Category, record  # noqa: PLC0415

    after = change.after
    after.full_clean()
    with transaction.atomic():
        after.save()
        record(
            AUDIT_ACTION,
            category=Category.CHANGE,
            request=change.request,
            obj=after,
            object_label=change.group.label(),
            details=audit_details(change),
        )
    after.applied(change.request)
    return after


class DirectChanges:
    """The default: a change is applied as soon as it is saved."""

    def submit(self, change: SettingsChange) -> Outcome:
        apply_change(change)
        return Outcome(applied=True, message=_("%(group)s saved.") % {"group": change.group.label()})

    def state(self, request: Any, group: type[SettingsGroup]) -> str:
        """A word shown next to the group's title while a change waits (e.g. for approval), or ""."""
        return ""


@cache
def _handler_class(path: str) -> type:
    return import_string(path)


def handler() -> DirectChanges:
    return _handler_class(getattr(settings, "SUPERAPP_SETTINGS_CHANGES", None) or DEFAULT_HANDLER)()
