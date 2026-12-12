"""System checks of the roles and scoping settings (``manage.py check``, and before every ``migrate``), and of the
directory connection's row (``manage.py check --database default``, and before every ``migrate``)."""

from django.conf import settings
from django.core import checks
from django.core.checks import Error, register
from django.core.exceptions import FieldDoesNotExist, ImproperlyConfigured


@register()
def check_roles(app_configs=None, **kwargs):
    from . import roles

    try:
        configured = roles.configured()
    except ImproperlyConfigured as exc:
        return [Error(str(exc), hint="See the README, Roles.", id="authentication.E010")]
    problems = []
    if any(role.scoped for role in configured) and not getattr(settings, "SUPERAPP_SCOPE_MODEL", None):
        problems.append(
            checks.Warning(
                "A role is scoped, but SUPERAPP_SCOPE_MODEL is not set: scoping is off and the role works everywhere.",
                hint="Set SUPERAPP_SCOPE_MODEL, or drop 'scoped' from the role.",
                id="authentication.W010",
            )
        )
    return problems


def _path_problem(model, path, target):
    """Why ``path`` from ``model`` does not lead to ``target`` ("" when it does)."""
    from django.contrib.admin.utils import get_fields_from_path

    if path == "pk":
        return "" if (model._meta.concrete_model or model) is target else f"'pk' on {model._meta.label}"
    try:
        fields = get_fields_from_path(model, path)
    except (FieldDoesNotExist, AttributeError, ValueError):
        return f"{model._meta.label}: no field path {path!r}"
    last = fields[-1]
    related = getattr(last, "related_model", None)
    if related is None or (related._meta.concrete_model or related) is not target:
        return f"{model._meta.label}: {path!r} does not lead to {target._meta.label}"
    return ""


@register()
def check_scoping(app_configs=None, **kwargs):
    from django.apps import apps

    from . import scoping

    label = getattr(settings, "SUPERAPP_SCOPE_MODEL", None)
    declared = getattr(settings, "SUPERAPP_SCOPE_PATHS", None) or {}
    if not label:
        return []
    try:
        target = scoping.scope_model()
        scoping._resolver()
    except (ImproperlyConfigured, ImportError) as exc:
        return [Error(str(exc), hint="See the README, Scoping.", id="authentication.E011")]
    problems = []
    for name in declared:
        try:
            apps.get_model(name)
        except (LookupError, ValueError):
            problems.append(f"SUPERAPP_SCOPE_PATHS names {name!r}, which is not an installed model.")
    for model in apps.get_models():
        try:
            paths = scoping.scope_paths(model)
        except scoping.UndeclaredScopeError:
            continue
        for path in paths or ():
            if problem := _path_problem(model, path, target):
                problems.append(f"Scope path {problem}.")
    return [
        Error(problem, hint="A scope path leads from the model to SUPERAPP_SCOPE_MODEL.", id="authentication.E012")
        for problem in problems
    ]


@register()
def check_passkey_forms(app_configs=None, **kwargs):
    """A project's own MFA_FORMS entry for a form that takes a passkey answer skips the shape checks and the counting of
    failed tries unless it subclasses forms.PasskeyAnswerForm."""
    from django.utils.module_loading import import_string

    from .forms import PasskeyAnswerForm
    from .settings import PASSKEY_FORMS

    configured = getattr(settings, "MFA_FORMS", None) or {}
    problems = []
    for key in PASSKEY_FORMS:
        path = configured.get(key)
        try:
            form = import_string(path) if path else None
        except ImportError:
            continue  # allauth reports it when the page is used
        if form is None or not issubclass(form, PasskeyAnswerForm):
            problems.append(
                checks.Warning(
                    f"MFA_FORMS[{key!r}] does not subclass the authentication app's PasskeyAnswerForm: passkey answers "
                    "on that page are not read by their shape first and failed tries are not counted.",
                    hint="Subclass the app's form for that key (see the README, Passkeys).",
                    id="authentication.W020",
                )
            )
    return problems


@register(checks.Tags.database)
def check_directory_sign_in(app_configs=None, databases=None, **kwargs):
    """An enabled directory connection while the project has directory sign-in off: its accounts can't sign in."""
    from django.db import DatabaseError

    from .directory.config import row, sign_in_on

    if sign_in_on() or not databases:
        return []
    try:
        found = row()
    except DatabaseError:  # not migrated yet
        return []
    if found is None or not found.enabled:
        return []
    return [
        checks.Warning(
            "A directory connection is enabled, but directory sign-in is off (SUPERAPP_DIRECTORY_SIGN_IN): directory "
            "accounts can't sign in.",
            hint="Set SUPERAPP_DIRECTORY_SIGN_IN = True (or the environment variable) to keep directory sign-in. The "
            "connection keeps its settings either way.",
            id="authentication.W030",
        )
    ]
