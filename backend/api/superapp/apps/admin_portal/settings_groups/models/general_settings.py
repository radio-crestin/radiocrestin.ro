import zoneinfo

from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from .settings_group import SettingsGroup


def time_zone_choices() -> list[tuple[str, str]]:
    """Every IANA time zone, and "" for the server's (``TIME_ZONE``)."""
    return [("", _("The server's time zone")), *((name, name) for name in sorted(zoneinfo.available_timezones()))]


def validate_time_zone(value: str) -> None:
    if value and value not in zoneinfo.available_timezones():
        raise ValidationError(
            _("“%(value)s” is not a time zone. Use a name like Europe/Berlin."), params={"value": value}
        )


class GeneralSettings(SettingsGroup):
    """The deployment's own settings: its name in the admin and the time zone every admin page shows times in."""

    settings_key = "general"
    settings_label = _("General")
    settings_description = _("The name shown in the admin and the time zone of every page")
    settings_section_order = 10
    settings_order = 10
    settings_icon = "settings"
    audit_values = ("site_name", "time_zone")
    settings_fieldsets = (
        (
            _("Name"),
            {"fields": ("site_name",), "description": _("What people see in the sidebar and the browser's tab.")},
        ),
        (
            _("Dates and times"),
            {"fields": ("time_zone",), "description": _("The time zone every page shows times in.")},
        ),
    )

    site_name = models.CharField(
        _("Site name"),
        max_length=60,
        blank=True,
        default="",
        help_text=_("Shown in the sidebar and the browser's title. Empty: the name the project sets."),
    )
    time_zone = models.CharField(
        _("Time zone"),
        max_length=64,
        blank=True,
        default="",
        choices=time_zone_choices,
        validators=[validate_time_zone],
        help_text=_("Every admin page shows its dates and times in this time zone. Empty: the server's."),
    )

    class Meta(SettingsGroup.Meta):
        verbose_name = _("general settings")
        verbose_name_plural = _("general settings")
