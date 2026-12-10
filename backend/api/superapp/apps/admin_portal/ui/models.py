"""What the admin theme remembers per person (README.md "Your preferences", "Columns").

UserPreference   one row per person: theme, table density, motion and language; blank = not chosen (the browser's
                 or the project's default applies). Saved by the account menu (ui/preferences.py).
ColumnChoice     the columns a person hid in one admin list (ui/model_admin.py), one row per person and list.
ExchangeUpload   an import's file between its preview and Confirm (ui/upload_store.py), removed by Confirm or once
                 it expired.
"""

from __future__ import annotations

from typing import ClassVar

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


def validate_language(value: str) -> None:
    """One of the project's LANGUAGES (checked here, not as model choices: those differ per project and would
    change the migration)."""
    if value and value not in dict(settings.LANGUAGES):
        raise ValidationError(_("%(value)s is not one of this site's languages."), params={"value": value})


class Theme(models.TextChoices):
    LIGHT = "light", _("Light")
    DARK = "dark", _("Dark")
    SYSTEM = "system", _("System")


class Density(models.TextChoices):
    COMFORTABLE = "comfortable", _("Comfortable")
    COMPACT = "compact", _("Compact")


class Motion(models.TextChoices):
    SYSTEM = "system", _("System")
    REDUCED = "reduced", _("Reduced")


class UserPreference(models.Model):
    """One person's own settings: they save at once and follow the person to every browser. The language also
    decides the admin's language (LanguagePreferenceMiddleware)."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="ui_preference",
        verbose_name=_("user"),
    )
    theme = models.CharField(_("theme"), max_length=10, choices=Theme.choices, blank=True)
    density = models.CharField(_("table density"), max_length=12, choices=Density.choices, blank=True)
    motion = models.CharField(_("motion"), max_length=10, choices=Motion.choices, blank=True)
    language = models.CharField(
        _("language"),
        max_length=15,
        blank=True,
        validators=[validate_language],
        help_text=_("Empty: the browser's language."),
    )
    updated_at = models.DateTimeField(_("last changed"), auto_now=True)

    class Meta:
        verbose_name = _("preferences")
        verbose_name_plural = _("preferences")

    def __str__(self) -> str:
        return str(self.user)


class ColumnChoice(models.Model):
    """The columns one person hid in one admin list."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+", verbose_name=_("user")
    )
    # The list, e.g. "shop.order" (the model's label).
    page = models.CharField(_("list"), max_length=100)
    hidden = models.JSONField(_("hidden columns"), default=list, blank=True)
    updated_at = models.DateTimeField(_("last changed"), auto_now=True)

    class Meta:
        verbose_name = _("column choice")
        verbose_name_plural = _("column choices")
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(fields=["user", "page"], name="admin_portal_columns_once"),
        ]

    def __str__(self) -> str:
        return f"{self.user} {self.page}"


class ExchangeUpload(models.Model):
    """An import's file, kept between the preview and Confirm (README.md "Import and export"): in the database, so
    every web container reads it."""

    # Random (uuid4 hex): the name the confirm form carries.
    name = models.CharField(_("name"), max_length=64, unique=True)
    data = models.BinaryField(_("data"))
    size = models.PositiveIntegerField(_("size"), default=0)
    created_at = models.DateTimeField(_("created"), default=timezone.now, db_index=True)

    class Meta:
        verbose_name = _("import upload")
        verbose_name_plural = _("import uploads")

    def __str__(self) -> str:
        return self.name
