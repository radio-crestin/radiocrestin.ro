"""Automatic audit entries for every admin save, delete and action (part of ``SuperAppModelAdmin``).

- Add and change: Django's change log hooks (``log_addition``, ``log_change``) write an entry naming the changed fields
  and inline rows, never their values (a value can be personal or secret). A change message given as words instead
  of Django's list (Archive / Unarchive: "Archived.") is the entry's ``details["summary"]``. A save that changed
  nothing (an empty message) writes none.
- Delete: recorded after the delete (one entry per row, in the same transaction as the delete; none if it failed).
- Actions: Django's bulk actions (the selected IDs) and unfold's list, row, detail, submit-line and hidden actions (the
  object). An exception is a failed entry (``PermissionDenied``: denied). Dialog actions are recorded when they are
  submitted, not when their form opens; actions marked ``@shows_own_page`` only show a page and are not recorded.
- When the code behind the page records an entry itself during the save (``record()``), the automatic one steps back:
  one entry per change.

``audit_admin = False`` turns it off for one admin.
"""

import functools
from dataclasses import replace
from typing import Any

from django.core.exceptions import PermissionDenied
from django.db import transaction

from .context import recorded
from .models import Category, Result
from .services import record

SELECTED_MAX = 100
_SINCE = "_superapp_audit_since"


def _names(message: Any) -> tuple[list[str], list[dict[str, str]]]:
    """The field names and inline rows Django's change message lists (no values)."""
    fields: list[str] = []
    related: list[dict[str, str]] = []
    for part in message if isinstance(message, list) else []:
        for verb, info in part.items():
            if not isinstance(info, dict):
                continue
            if "object" in info:
                related.append({"verb": verb, "model": str(info.get("name", "")), "object": str(info["object"])})
                related[-1]["fields"] = ", ".join(str(f) for f in info.get("fields", []))
            else:
                fields += [str(f) for f in info.get("fields", [])]
    return fields, related


def _summary(message: Any) -> str:
    """A change message given as words ("Archived."), not as Django's list: it says what changed."""
    return "" if isinstance(message, list) else str(message or "").strip()


class AuditAdminMixin:
    # False: no automatic entries for this admin.
    audit_admin: bool = True

    def audit_admin_enabled(self) -> bool:
        return bool(self.audit_admin)

    # --- add, change ---------------------------------------------------------------------------------------------

    def save_form(self, request, form, change):
        setattr(request, _SINCE, recorded(request))
        return super().save_form(request, form, change)

    def _record_change(self, request, obj, verb: str, message: Any) -> None:
        if not self.audit_admin_enabled():
            return
        if recorded(request) > getattr(request, _SINCE, recorded(request)):
            return  # the page's own code recorded this save
        fields, related = _names(message)
        summary = _summary(message)
        if verb == "change" and not fields and not related and not summary:
            return  # nothing changed
        details: dict[str, Any] = {"fields": fields}
        if related:
            details["related"] = related
        if summary:
            details["summary"] = summary
        record(f"{obj._meta.label_lower}.{verb}", category=Category.CHANGE, request=request, obj=obj, details=details)

    def log_addition(self, request, obj, message):
        self._record_change(request, obj, "create", message)
        return super().log_addition(request, obj, message)

    def log_change(self, request, obj, message):
        self._record_change(request, obj, "change", message)
        return super().log_change(request, obj, message)

    # --- delete --------------------------------------------------------------------------------------------------

    def delete_model(self, request, obj):
        parent = super()
        self._record_deletes(request, [obj], lambda: parent.delete_model(request, obj))

    def delete_queryset(self, request, queryset):
        parent = super()
        self._record_deletes(request, list(queryset), lambda: parent.delete_queryset(request, queryset))

    def _record_deletes(self, request, objs: list[Any], delete) -> None:
        if not self.audit_admin_enabled():
            delete()
            return
        gone = [(obj._meta.label_lower, str(obj.pk), str(obj)) for obj in objs]
        with transaction.atomic():
            since = recorded(request)
            delete()
            if recorded(request) > since:
                return
            for label, pk, name in gone:
                record(
                    f"{label}.delete",
                    category=Category.CHANGE,
                    request=request,
                    object_type=label,
                    object_id=pk,
                    object_label=name,
                )

    # --- Django bulk actions -------------------------------------------------------------------------------------

    def get_actions(self, request):
        actions = super().get_actions(request)
        if not self.audit_admin_enabled():
            return actions
        # delete_selected is recorded row by row by delete_queryset.
        audited = {}
        for key, (func, name, description) in actions.items():
            if name != "delete_selected":
                func = self._audited_bulk_action(func, name, description)
            audited[key] = (func, name, description)
        return audited

    def _audited_bulk_action(self, func, name: str, description: Any):
        opts = self.model._meta

        @functools.wraps(func)
        def audited(modeladmin, request, queryset):
            count = queryset.count()
            selected = [str(pk) for pk in queryset.values_list("pk", flat=True)[:SELECTED_MAX]]
            details = {"action": str(description), "count": count, "selected": selected}
            try:
                response = func(modeladmin, request, queryset)
            except PermissionDenied:
                self._record_action(request, opts, name, Result.DENIED, details)
                raise
            except Exception:
                self._record_action(request, opts, name, Result.FAILED, details)
                raise
            self._record_action(request, opts, name, Result.SUCCESS, details)
            return response

        return audited

    # --- unfold actions ------------------------------------------------------------------------------------------

    def get_unfold_action(self, action: str):
        unfold_action = super().get_unfold_action(action)
        # Always wrapped, the wrapper reads the setting on each call (the URLs are built once). One wrapper per action
        # and admin instance: the URL views and the POST-only guard compare the methods.
        cache = self.__dict__.setdefault("_superapp_audited_actions", {})
        if action not in cache:
            cache[action] = self._audited_unfold_action(unfold_action, action)
        return replace(unfold_action, method=cache[action])

    def _audited_unfold_action(self, unfold_action, name: str):
        method = unfold_action.method
        opts = self.model._meta
        description = str(unfold_action.description)

        @functools.wraps(method)
        def audited(request, *args, **kwargs):
            skip = (
                not self.audit_admin_enabled()
                or getattr(method, "shows_own_page", False)
                or (getattr(method, "dialog", None) and request.method in ("GET", "HEAD"))
            )
            if skip:
                return method(request, *args, **kwargs)
            obj = args[0] if args and hasattr(args[0], "_meta") else None
            object_id = kwargs.get("object_id") or (obj.pk if obj is not None else "")
            details = {"action": description}
            try:
                response = method(request, *args, **kwargs)
            except PermissionDenied:
                self._record_action(request, opts, name, Result.DENIED, details, obj, object_id)
                raise
            except Exception:
                self._record_action(request, opts, name, Result.FAILED, details, obj, object_id)
                raise
            self._record_action(request, opts, name, Result.SUCCESS, details, obj, object_id)
            return response

        return audited

    def _record_action(self, request, opts, name, result, details, obj=None, object_id="") -> None:
        record(
            f"{opts.label_lower}.action.{name}",
            category=Category.ACTION,
            request=request,
            obj=obj,
            object_type=opts.label_lower,
            object_id=str(object_id or ""),
            result=result,
            details=details,
        )
