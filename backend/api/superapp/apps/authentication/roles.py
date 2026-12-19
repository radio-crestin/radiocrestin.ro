"""Roles: an ordered list of Django groups whose permissions the project declares once, in its settings.

    SUPERAPP_ROLES = [
        {"key": "viewer", "name": _("Read only"), "permissions": ["*.view_*"]},
        {"key": "editor", "name": _("Editor"), "permissions": ["*.add_*", "*.change_*"], "exclude": ["auth.*"]},
        {"key": "admin", "name": _("Administrator"), "permissions": ["*"], "scoped": False},
    ]

Lowest first: each role holds everything of the role before it, plus the permissions its own patterns match
("app_label.codename", shell-style wildcards) minus those its ``exclude`` patterns match. Each role is a Django
``Group`` named after the role; nothing here replaces Django's permission system: ``user.has_perm()``, the admin and
``permission_required`` read the groups as always.

- ``sync()`` runs after every ``migrate`` (and ``manage.py sync_roles``): each role's group holds exactly what is
  declared (a permission no longer declared is taken away), and its members are exactly the accounts with that role.
- An account has one role (``User.role``, empty for none). Saving the account keeps it in its role's group and out of
  every other role's; groups that are not roles are left alone.
- ``staff`` (default True): an account with the role reaches the admin site (``is_staff``). ``scoped`` (default
  False): the role works only on the account's own scopes (scoping.py).
- Superusers are not a role: ``is_superuser`` stays Django's flag, granted only by superusers (privileged.py).

Without ``SUPERAPP_ROLES`` (the default) roles are off: no group is touched and the admin shows no role field.
"""

from __future__ import annotations

import fnmatch
import logging
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils import translation

logger = logging.getLogger(__name__)

ROLE_KEYS = frozenset({"key", "name", "permissions", "exclude", "staff", "scoped", "group", "description"})


@dataclass(frozen=True)
class Role:
    key: str
    name: Any  # text or lazy text, shown in the admin
    permissions: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    staff: bool = True
    scoped: bool = False
    group: str = ""  # the Django group's name; empty: the role's name in the source language
    description: Any = ""
    rank: int = field(default=0, compare=False)

    @property
    def group_name(self) -> str:
        if self.group:
            return self.group
        with translation.override(None):  # stable across languages: the name as written in the settings
            return str(self.name)

    def __str__(self) -> str:
        return str(self.name)


def _parse(entry: Any, rank: int) -> Role:
    if not isinstance(entry, dict):
        raise ImproperlyConfigured(f"SUPERAPP_ROLES[{rank}] must be a dict, not {type(entry).__name__}.")
    unknown = set(entry) - ROLE_KEYS
    if unknown:
        raise ImproperlyConfigured(f"SUPERAPP_ROLES[{rank}] has unknown keys: {', '.join(sorted(unknown))}.")
    key = entry.get("key")
    if not isinstance(key, str) or not key.strip() or len(key) > 64:
        raise ImproperlyConfigured(f"SUPERAPP_ROLES[{rank}] needs a 'key' (text, at most 64 characters).")
    patterns = {}
    for name in ("permissions", "exclude"):
        value = entry.get(name, ())
        if isinstance(value, str) or not all(isinstance(item, str) for item in value):
            raise ImproperlyConfigured(f"SUPERAPP_ROLES[{rank}] ({key}): '{name}' must be a list of patterns.")
        patterns[name] = tuple(value)
    return Role(
        key=key,
        name=entry.get("name") or key,
        permissions=patterns["permissions"],
        exclude=patterns["exclude"],
        staff=bool(entry.get("staff", True)),
        scoped=bool(entry.get("scoped", False)),
        group=str(entry.get("group") or ""),
        description=entry.get("description", ""),
        rank=rank,
    )


def configured() -> list[Role]:
    """The project's roles, lowest first. ImproperlyConfigured for a setting that doesn't add up."""
    raw = getattr(settings, "SUPERAPP_ROLES", None) or ()
    found = [_parse(entry, rank) for rank, entry in enumerate(raw)]
    for kind, values in (("key", [r.key for r in found]), ("group", [r.group_name for r in found])):
        doubles = sorted({value for value in values if values.count(value) > 1})
        if doubles:
            raise ImproperlyConfigured(f"SUPERAPP_ROLES: two roles have the same {kind}: {', '.join(doubles)}.")
    return found


def enabled() -> bool:
    return bool(getattr(settings, "SUPERAPP_ROLES", None))


def get(key: str | None) -> Role | None:
    """The role with this key, or None (no key, or one the settings no longer name)."""
    if not key:
        return None
    return next((role for role in configured() if role.key == key), None)


def choices() -> list[tuple[str, str]]:
    return [(role.key, str(role.name)) for role in configured()]


def group_ids() -> set[int]:
    """The ids of the groups that are roles (synced, never edited by hand)."""
    from .models import RoleGroup

    return set(RoleGroup.objects.values_list("group_id", flat=True)) if enabled() else set()


def group_of(role: Role):
    """The role's group, or None before the first sync."""
    from .models import RoleGroup

    found = RoleGroup.objects.filter(key=role.key).select_related("group").first()
    return found.group if found is not None else None


def _matches(name: str, patterns: Iterable[str]) -> bool:
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in patterns)


def permissions_by_role(available: Iterable[str]) -> dict[str, set[str]]:
    """Each role's permissions ("app_label.codename") among ``available``: the lower roles' and its own."""
    names = sorted(set(available))
    held: set[str] = set()
    found: dict[str, set[str]] = {}
    for role in configured():
        own = {name for name in names if _matches(name, role.permissions) and not _matches(name, role.exclude)}
        held = held | own
        found[role.key] = set(held)
    return found


def rank(user) -> int:
    """The account's place in the ladder: -1 without a role."""
    role = get(getattr(user, "role", ""))
    return role.rank if role is not None else -1


def assignable(actor, target=None) -> list[Role]:
    """The roles ``actor`` may give: superusers any; others only up to their own role, and never to themselves."""
    every = configured()
    if getattr(actor, "is_superuser", False):
        return every
    if target is not None and target.pk is not None and target.pk == getattr(actor, "pk", None):
        return []
    return [role for role in every if role.rank <= rank(actor)]


def may_change_role(actor, target) -> bool:
    """Whether ``actor`` may change ``target``'s role at all: never their own (unless superuser), and never an account
    above their own rank."""
    if getattr(actor, "is_superuser", False):
        return True
    if target.pk is not None and target.pk == actor.pk:
        return False
    return rank(target) <= rank(actor)


def _all_permissions(apps=None) -> dict[str, Any]:
    from django.apps import apps as global_apps

    permission_model = (apps or global_apps).get_model("auth", "Permission")
    # Only installed apps: an app taken out of INSTALLED_APPS leaves its permissions in the table, and a pattern such
    # as "*.view_*" would hand them out again.
    installed = [config.label for config in global_apps.get_app_configs()]
    rows = permission_model.objects.select_related("content_type").filter(content_type__app_label__in=installed)
    return {f"{row.content_type.app_label}.{row.codename}": row for row in rows}


@dataclass
class SyncReport:
    """What ``sync`` changed (or, dry, would change), per role key."""

    added: dict[str, list[str]] = field(default_factory=dict)
    removed: dict[str, list[str]] = field(default_factory=dict)
    members: dict[str, int] = field(default_factory=dict)
    created_groups: list[str] = field(default_factory=list)
    renamed_groups: list[tuple[str, str]] = field(default_factory=list)
    retired_groups: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(
            self.created_groups
            or self.renamed_groups
            or self.retired_groups
            or any(self.added.values())
            or any(self.removed.values())
        )


def sync(apps=None, *, dry_run: bool = False) -> SyncReport:
    """Make every role's group exactly what the settings declare: its name, its permissions and its members.

    A role taken out of the settings loses its group (with the group's permissions and members). One transaction, so a
    running site never sees half of the roles changed. ``apps`` is a migration state's registry (post_migrate) or
    None (the live models).
    """
    from django.apps import apps as global_apps
    from django.db import transaction

    registry = apps or global_apps
    report = SyncReport()
    roles = configured()
    group_model = registry.get_model("auth", "Group")
    role_group_model = registry.get_model("authentication", "RoleGroup")
    user_model = registry.get_model(*settings.AUTH_USER_MODEL.split("."))
    every = _all_permissions(registry) if roles else {}
    wanted = permissions_by_role(every)
    keys = {role.key for role in roles}
    with transaction.atomic():
        for retired in role_group_model.objects.exclude(key__in=keys).select_related("group"):
            report.retired_groups.append(retired.group.name)
            if not dry_run:
                retired.group.delete()  # its permissions and members go with it (the RoleGroup row too)
        for role in roles:
            link = role_group_model.objects.filter(key=role.key).select_related("group").first()
            group = link.group if link is not None else group_model.objects.filter(name=role.group_name).first()
            members = user_model.objects.filter(role=role.key)
            report.members[role.key] = members.count()
            if group is None:
                report.created_groups.append(role.group_name)
                report.added[role.key] = sorted(wanted[role.key])
                if dry_run:
                    continue
                group = group_model.objects.create(name=role.group_name)
            elif group.name != role.group_name:
                report.renamed_groups.append((group.name, role.group_name))
                if not dry_run:
                    group.name = role.group_name
                    group.save(update_fields=["name"])
            if link is None and not dry_run:
                role_group_model.objects.create(key=role.key, group=group)
            if group.pk is not None and role.group_name not in report.created_groups:
                current = {
                    f"{app}.{codename}"
                    for app, codename in group.permissions.values_list("content_type__app_label", "codename")
                }
                report.added[role.key] = sorted(wanted[role.key] - current)
                report.removed[role.key] = sorted(current - wanted[role.key])
            if dry_run:
                continue
            group.permissions.set([every[name] for name in sorted(wanted[role.key])])
            group.user_set.set(members)
    if report.changed and not dry_run:
        logger.info(
            "Roles synced: %s%s",
            "; ".join(f"{key} +{len(report.added[key])} -{len(report.removed.get(key, []))}" for key in report.added),
            f"; removed groups of retired roles: {', '.join(report.retired_groups)}" if report.retired_groups else "",
        )
    return report


def apply_to_user(user) -> None:
    """Put a saved account in its role's group and out of every other role's group (other groups stay)."""
    if not enabled() or user.pk is None:
        return
    role = get(user.role)
    keep = group_of(role) if role is not None else None
    stale = [group for group in user.groups.filter(pk__in=group_ids()) if keep is None or group.pk != keep.pk]
    if stale:
        user.groups.remove(*stale)
    if keep is not None and not user.groups.filter(pk=keep.pk).exists():
        user.groups.add(keep)
    for name in ("_perm_cache", "_group_perm_cache", "_user_perm_cache"):
        user.__dict__.pop(name, None)
