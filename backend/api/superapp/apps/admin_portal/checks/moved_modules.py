"""admin_portal.E004: a setting still names a module that moved from the component's top folder (the middleware to
middleware/, the search palette to ui/; CHANGELOG.md): Django would fail to import it on the first request.
"""

from django.conf import settings
from django.core import checks

PACKAGE = "superapp.apps.admin_portal"
MOVED = {
    f"{PACKAGE}.body_limit.": f"{PACKAGE}.middleware.body_limit.",
    f"{PACKAGE}.server_timing.": f"{PACKAGE}.middleware.server_timing.",
    f"{PACKAGE}.search.": f"{PACKAGE}.ui.search.",
}
SETTINGS = ("MIDDLEWARE", "FILE_UPLOAD_HANDLERS")


def _named_paths() -> list[tuple[str, str]]:
    """(setting, dotted path) of every path the settings name that could be one of ours."""
    named = [(name, path) for name in SETTINGS for path in getattr(settings, name, ()) if isinstance(path, str)]
    command = (getattr(settings, "UNFOLD", {}) or {}).get("COMMAND", {}) or {}
    if isinstance(command.get("search_callback"), str):
        named.append(('UNFOLD["COMMAND"]["search_callback"]', command["search_callback"]))
    return named


@checks.register()
def check_moved_modules(app_configs=None, **kwargs) -> list[checks.CheckMessage]:
    errors = []
    for setting, path in _named_paths():
        for old, new in MOVED.items():
            if path.startswith(old):
                errors.append(
                    checks.Error(
                        f"{setting} names {path!r}, which moved.",
                        hint=f"Write {new + path.removeprefix(old)!r}.",
                        id="admin_portal.E004",
                    )
                )
    return errors
