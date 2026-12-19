"""Scoping: an account limited to its own scopes (sites, branches, customers, tenants...) of one model.

    SUPERAPP_SCOPE_MODEL = "sites.Site"                     # off while unset (the default)
    SUPERAPP_SCOPES_FOR_USER = "sites.scopes.for_user"      # optional: user -> the scopes it may work on

Who is limited: every active account except superusers and the accounts whose role has ``scoped`` False (roles.py);
an account without a role is limited too (deny by default). Inactive and anonymous accounts have no scope at all.

Each model that lives in a scope says where its scope is: ``scope_path = "site"`` (a path to the scope model, like
``"order__site"``; several as a tuple; ``"pk"`` on the scope model itself), or ``scope_path = None`` for a model of
no scope. A component's model the project can't edit is declared in ``SUPERAPP_SCOPE_PATHS``
(``{"app_label.Model": ("site",)}``). A model that declares neither is refused by ``visible_to`` (fail closed):

    visible_to(Device.objects.all(), request.user)          # the rows the account may view (model permission too)
    request.user.has_perm("devices.change_device", device)  # the model permission and the object in scope
    ensure_may(request.user, "devices.change_device", device.site_id)  # a service's own check: PermissionDenied
    ScopedAdminMixin                                        # admin pages: list, objects, choices and saves in scope

With the multi-tenant component, point ``SUPERAPP_SCOPE_MODEL`` at ``TENANT_MODEL``: the scopes come from the tenant
model's ``get_tenants_for_user`` (one membership model, not two), and while a tenant is chosen in the switcher the
scope narrows to it.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from django.conf import settings
from django.contrib.auth.backends import BaseBackend
from django.core.exceptions import FieldDoesNotExist, ImproperlyConfigured, PermissionDenied
from django.db.models import Model, Q, QuerySet
from django.utils.module_loading import import_string
from django.utils.translation import gettext as _

from . import roles

_KEPT = "_superapp_scope"  # the account's scope, kept on the user object for the request


class UndeclaredScopeError(LookupError):
    """A model that never said where its scope is: refused, never shown whole."""


@dataclass(frozen=True)
class Scope:
    """The scopes an account may work on: all of them, or exactly ``ids`` (primary keys of the scope model)."""

    all: bool
    ids: frozenset

    def allows(self, scope_id: Any) -> bool:
        return self.all or (scope_id is not None and scope_id in self.ids)


EVERY_SCOPE = Scope(all=True, ids=frozenset())
NO_SCOPE = Scope(all=False, ids=frozenset())


def scope_model_label() -> str | None:
    return getattr(settings, "SUPERAPP_SCOPE_MODEL", None) or None


def enabled() -> bool:
    return scope_model_label() is not None


def scope_model() -> type[Model]:
    from django.apps import apps

    label = scope_model_label()
    if not label:
        raise ImproperlyConfigured("Scoping is off: SUPERAPP_SCOPE_MODEL is not set.")
    try:
        return apps.get_model(label)
    except (LookupError, ValueError) as exc:
        raise ImproperlyConfigured(f"SUPERAPP_SCOPE_MODEL = {label!r} is not an installed model.") from exc


def _resolver():
    """The function that gives an account's scopes: the setting, else the scope model's own classmethod
    (``get_scopes_for_user``, or multi-tenant's ``get_tenants_for_user``)."""
    path = getattr(settings, "SUPERAPP_SCOPES_FOR_USER", None)
    if path:
        return import_string(path) if isinstance(path, str) else path
    model = scope_model()
    for name in ("get_scopes_for_user", "get_tenants_for_user"):
        found = getattr(model, name, None)
        if callable(found):
            return found
    raise ImproperlyConfigured(
        f"{model._meta.label} has no get_scopes_for_user(user): set SUPERAPP_SCOPES_FOR_USER to a function that "
        "returns an account's scopes."
    )


def _current_tenant_id() -> Any:
    """The tenant chosen in multi-tenant's switcher, when it is an object of the scope model; else None."""
    from django.apps import apps

    if not apps.is_installed("superapp.apps.multi_tenant"):
        return None
    from django_multitenant.utils import get_current_tenant

    tenant = get_current_tenant()
    if tenant is None or not isinstance(tenant, scope_model()):
        return None
    return tenant.pk


def is_limited(user) -> bool:
    """Whether the account works only on its own scopes (see the module)."""
    if getattr(user, "is_superuser", False):
        return False
    role = roles.get(getattr(user, "role", ""))
    return role is None or role.scoped


def user_scope(user) -> Scope:
    """The scopes this account may work on, kept on the user object for the request (``forget``)."""
    if not enabled():
        return EVERY_SCOPE
    if user is None or not getattr(user, "is_authenticated", False) or not getattr(user, "is_active", False):
        return NO_SCOPE
    current = _current_tenant_id()
    key = (getattr(user, "role", ""), user.is_superuser, current)
    kept = user.__dict__.get(_KEPT)
    if kept is not None and kept[0] == key:
        return kept[1]
    if not is_limited(user):
        scope = EVERY_SCOPE if current is None else Scope(all=False, ids=frozenset({current}))
    else:
        found = _resolver()(user)
        if isinstance(found, QuerySet):
            ids = set(found.values_list("pk", flat=True))
        else:
            ids = {getattr(item, "pk", item) for item in (found or ())}
        if current is not None:
            ids &= {current}
        scope = Scope(all=False, ids=frozenset(ids))
    user.__dict__[_KEPT] = (key, scope)
    return scope


def forget(user) -> None:
    """The account's scopes changed in this request: read them again."""
    user.__dict__.pop(_KEPT, None)


def _declared_paths() -> dict[str, Any]:
    return {label.lower(): paths for label, paths in (getattr(settings, "SUPERAPP_SCOPE_PATHS", None) or {}).items()}


def scope_paths(model: type[Model]) -> tuple[str, ...] | None:
    """The model's paths to its scope, or None for a model of no scope. UndeclaredScopeError when it says neither."""
    concrete = model._meta.concrete_model or model
    for candidate in (model, concrete):
        declared = _declared_paths()
        if candidate._meta.label_lower in declared:
            paths = declared[candidate._meta.label_lower]
            break
        if hasattr(candidate, "scope_path"):
            paths = candidate.scope_path
            break
    else:
        if enabled() and concrete is scope_model():
            return ("pk",)
        raise UndeclaredScopeError(
            f"{model._meta.label} declares no scope_path (nor a line in SUPERAPP_SCOPE_PATHS): set it to the path "
            "to its scope, or to None for a model of no scope."
        )
    if paths is None:
        return None
    return (paths,) if isinstance(paths, str) else tuple(paths)


def is_declared(model: type[Model]) -> bool:
    try:
        scope_paths(model)
    except UndeclaredScopeError:
        return False
    return True


def scope_filter(queryset: QuerySet, user) -> QuerySet:
    """Only the rows of ``queryset`` at the account's scopes (no permission check; ``visible_to`` adds it)."""
    if not enabled():
        return queryset
    paths = scope_paths(queryset.model)
    if paths is None:
        return queryset
    scope = user_scope(user)
    if scope.all:
        return queryset
    rule = Q(pk__in=[])
    for path in paths:
        rule |= Q(**{"pk__in" if path == "pk" else f"{path}__in": scope.ids})
    if any("__" in path for path in paths):
        # A path across a to-many relation would repeat rows; a subquery keeps the queryset deletable (no distinct()).
        return queryset.filter(pk__in=queryset.model._base_manager.filter(rule).values("pk"))
    return queryset.filter(rule)


def visible_to(queryset: QuerySet, user, action: str = "view") -> QuerySet:
    """The rows of ``queryset`` the account may ``action`` (view, change, delete...): none without that permission on
    the model, else those at its scopes. A model that declares no scope is refused (UndeclaredScopeError)."""
    opts = queryset.model._meta
    if enabled():
        scope_paths(queryset.model)  # an undeclared model is refused first, whoever asks
    if not user.has_perm(f"{opts.app_label}.{action}_{opts.model_name}"):
        return queryset.none()
    return scope_filter(queryset, user)


def scope_ids_of(obj: Model) -> set:
    """The scopes an object lies at, read from the database for a saved object (a change in memory can't move it
    into scope), from its fields for an unsaved one."""
    paths = scope_paths(type(obj)) or ()
    if obj.pk is not None and paths:
        columns = ["pk" if path == "pk" else f"{path}__pk" for path in paths]
        rows = type(obj)._default_manager.filter(pk=obj.pk).values_list(*columns)
        return {value for row in rows for value in row if value is not None}
    return scope_ids_in_memory(obj) or set()


def scope_ids_in_memory(obj: Model) -> set | None:
    """The scopes an object's fields name now, as changed in memory: where a save would put it. None when a path
    goes through a many-to-many relation (only the database knows those)."""
    from django.core.exceptions import ObjectDoesNotExist
    from django.db.models import Manager

    found = set()
    for path in scope_paths(type(obj)) or ():
        if path == "pk":
            found.add(obj.pk)
            continue
        value: Any = obj
        for part in path.split("__"):
            try:
                value = getattr(value, part)
            except (AttributeError, ObjectDoesNotExist):
                value = None
            if isinstance(value, Manager):
                return None
            if value is None:
                break
        if value is not None:
            found.add(getattr(value, "pk", value))
    found.discard(None)
    return found


def in_scope(user, obj: Model) -> bool:
    """Whether the saved object lies at one of the account's scopes (an object of no scope: yes)."""
    if not enabled() or scope_paths(type(obj)) is None:
        return True
    scope = user_scope(user)
    return scope.all or bool(scope_ids_of(obj) & scope.ids)


def placed_in_scope(user, obj: Model) -> bool:
    """Whether ``obj``, as it is in memory, would lie only at the account's scopes (a create or a change)."""
    if not enabled() or scope_paths(type(obj)) is None:
        return True
    scope = user_scope(user)
    if scope.all:
        return True
    ids = scope_ids_in_memory(obj)
    if ids is None:  # through a many-to-many relation: as saved
        ids = scope_ids_of(obj) if obj.pk is not None else set()
    return bool(ids) and ids <= scope.ids


def ensure_may(user, permission: str, *scope_ids: Any) -> None:
    """A service's own check: ``user`` holds ``permission`` and every scope given is one of theirs."""
    if user is None or not user.has_perm(permission):
        raise PermissionDenied(
            _("You don't have the permission for this (%(permission)s).") % {"permission": permission}
        )
    if scope_ids:
        scope = user_scope(user)
        if not all(scope.allows(scope_id) for scope_id in scope_ids):
            raise PermissionDenied(_("This belongs to a scope that isn't one of yours."))


def ensure_visible(model: type[Model], pks: Iterable[Any], user) -> None:
    """Every row of ``model`` named by ``pks`` lies at the account's scopes (one query)."""
    wanted = set(pks)
    if wanted and scope_filter(model._default_manager.filter(pk__in=wanted), user).count() != len(wanted):
        raise PermissionDenied(_("This belongs to a scope that isn't one of yours."))


def _permission_model(perm: str) -> type[Model] | None:
    from django.apps import apps

    app_label, _dot, codename = perm.partition(".")
    try:
        return apps.get_model(app_label, codename.rsplit("_", 1)[-1])
    except LookupError:
        return None


class ScopeBackend(BaseBackend):
    """Answers object checks only: ``user.has_perm(perm, obj)`` is True when the account holds ``perm`` on the model
    and ``obj`` lies at one of its scopes. An object of no scope: only for a permission of a model of no scope. Says
    nothing without an object, while scoping is off, or for a model that declares no scope."""

    def has_perm(self, user_obj, perm, obj=None):
        if obj is None or not isinstance(obj, Model) or not enabled() or not getattr(user_obj, "is_active", False):
            return False
        try:
            paths = scope_paths(type(obj))
        except UndeclaredScopeError:
            return False
        if not user_obj.has_perm(perm):
            return False
        about = _permission_model(perm)
        concrete = type(obj)._meta.concrete_model
        if about is not None and paths is not None and about._meta.concrete_model is not concrete:
            return False  # a permission of another model says nothing about this object
        if paths is None:
            if about is None:
                return True
            try:
                return scope_paths(about) is None
            except UndeclaredScopeError:
                return False
        return in_scope(user_obj, obj)


class ScopedAdminMixin:
    """For admin pages of scoped models (before ``SuperAppModelAdmin`` in the bases): the list shows only rows at
    the account's scopes (others answer "not found"), relation filters offer only values found in those rows, choices
    of scoped models are limited to the account's, and a save that would put an object outside them is refused."""

    def get_queryset(self, request):
        return scope_filter(super().get_queryset(request), request.user)

    def _object_allowed(self, request, obj) -> bool:
        return obj is None or in_scope(request.user, obj)

    def has_view_permission(self, request, obj=None):
        return super().has_view_permission(request, obj) and self._object_allowed(request, obj)

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and self._object_allowed(request, obj)

    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj) and self._object_allowed(request, obj)

    def _limit(self, db_field, request, kwargs):
        related = db_field.related_model
        if related is not None and enabled() and is_declared(related) and "queryset" not in kwargs:
            kwargs["queryset"] = scope_filter(related._default_manager.all(), request.user)
        return kwargs

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        return super().formfield_for_foreignkey(db_field, request, **self._limit(db_field, request, kwargs))

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        return super().formfield_for_manytomany(db_field, request, **self._limit(db_field, request, kwargs))

    def get_list_filter(self, request):
        from django.contrib.admin import RelatedOnlyFieldListFilter
        from django.contrib.admin.utils import get_fields_from_path

        filters = list(super().get_list_filter(request))
        if not enabled() or user_scope(request.user).all:
            return filters
        scoped = []
        for entry in filters:
            try:
                relation = isinstance(entry, str) and get_fields_from_path(self.model, entry)[-1].is_relation
            except (FieldDoesNotExist, AttributeError):
                relation = False
            scoped.append((entry, RelatedOnlyFieldListFilter) if relation else entry)
        return scoped

    def save_model(self, request, obj, form, change):
        if not placed_in_scope(request.user, obj):
            raise PermissionDenied(_("This would put the object in a scope that isn't one of yours."))
        super().save_model(request, obj, form, change)
