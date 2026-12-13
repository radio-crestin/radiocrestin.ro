"""admin_portal.E003: no template or stylesheet loads a file from another host (utils/offline_assets.py)."""

from django.core import checks


@checks.register(checks.Tags.templates, checks.Tags.security)
def check_offline_assets(app_configs=None, **kwargs) -> list[checks.CheckMessage]:
    """admin_portal.E003 for every script, stylesheet, font or image a template or stylesheet loads from another
    host (utils/offline_assets.py): pages load them from the project's own static files."""
    from ..utils.offline_assets import external_assets  # noqa: PLC0415

    return [
        checks.Error(
            f"{path}:{line} loads {address} from another host.",
            hint="Put the file in the app's static folder at an exact version (vendor.json) and load it with "
            "{% static %}: projects run without internet access and their policy names no other host.",
            id="admin_portal.E003",
        )
        for path, line, address in external_assets()
    ]
