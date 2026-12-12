"""admin_portal.E201 / E202: SUPERAPP_THEME is a theme (a built-in's name, or the import path of a Theme: ours or
another mini app's), SUPERAPP_THEME_ACCENT is a #RRGGBB colour; W201: the theme is set by a former name, which still
works; W202: a stylesheet or script the theme names is no static file; E203: the themes' templates have their
loader."""

from django.conf import settings
from django.contrib.staticfiles import finders
from django.core import checks

from ..package import here
from . import ALIASES, PATHS, colors, find


@checks.register(checks.Tags.templates)
def check_theme_settings(app_configs=None, **kwargs) -> list[checks.CheckMessage]:
    errors = []
    name = getattr(settings, "SUPERAPP_THEME", None)
    if name in ALIASES:
        errors.append(
            checks.Warning(
                f"SUPERAPP_THEME is {name!r}, the former name of the {ALIASES[name]!r} theme.",
                hint=f'Set SUPERAPP_THEME = "{PATHS[ALIASES[name]]}"; the old name will stop working in a later version.',
                id="admin_portal.W201",
            )
        )
    elif name is not None and (why := find(name)[1]):
        errors.append(
            checks.Error(
                f"SUPERAPP_THEME is no theme: {why}.",
                hint=f'Set it to a built-in theme ("{PATHS["dashboard"]}", or "dashboard" / "unfold") or to the '
                "import path of a Theme in your own mini app (themes/README.md \"A theme in your own mini app\").",
                id="admin_portal.E201",
            )
        )
    theme = find(name)[0] if name is not None else None
    for path in (*theme.stylesheets, *theme.scripts) if theme else ():
        if not finders.find(path):
            errors.append(
                checks.Warning(
                    f"The {theme.name!r} theme loads {path!r}, which no static files finder has.",
                    hint="Put it in its mini app's static/ folder, under that path.",
                    id="admin_portal.W202",
                )
            )
    accent = getattr(settings, "SUPERAPP_THEME_ACCENT", "")
    if accent and not colors.is_hex(accent):
        errors.append(
            checks.Error(
                f"SUPERAPP_THEME_ACCENT is {accent!r}, which is no #RRGGBB colour.",
                hint='Write it as six hex digits, e.g. "#0072E9".',
                id="admin_portal.E202",
            )
        )
    return errors


LOADER = here(".themes.loaders.Loader")


def _loader_names(loaders) -> list[str]:
    """Every loader's dotted path, those a cached loader wraps included."""
    names = []
    for entry in loaders:
        name, *args = (entry,) if isinstance(entry, str) else entry
        names.append(name)
        if name == "django.template.loaders.cached.Loader" and args:
            names += _loader_names(args[0])
    return names


@checks.register(checks.Tags.templates)
def check_theme_loader(app_configs=None, **kwargs) -> list[checks.CheckMessage]:
    engines = [engine for engine in settings.TEMPLATES if engine["BACKEND"].endswith("DjangoTemplates")]
    if any(LOADER in _loader_names(engine.get("OPTIONS", {}).get("loaders", [])) for engine in engines):
        return []
    return [
        checks.Error(
            "No template engine has the themes' loader, so the admin's templates are not found.",
            hint=f'TEMPLATES was set after extend_superapp_settings ran: add "{LOADER}" to OPTIONS["loaders"], '
            "before the app_directories loader (themes/README.md \"Folders\").",
            id="admin_portal.E203",
        )
    ]
