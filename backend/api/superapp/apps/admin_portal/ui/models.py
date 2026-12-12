"""What the admin theme remembers per person (ui/preferences.py, ui/columns.py).

UserPreference   one row per person: theme, table density, motion, page width, language and keyboard shortcuts; blank = not
                 chosen (the browser's or the project's default applies). Saved by the account menu, Settings and the
                 shortcuts drawer (ui/preferences.py).
ColumnChoice     one person's table settings of one admin list (ui/columns.py): the columns they hid, the order they
                 put them in, wrapped cells; one row per person and list.
SavedView        a list's view a person saved ("+ Save as": its search and filters as a query string), shown as a tab
                 (ui/list_views.py); their own only, in the order they dragged them to.
ExchangeUpload   an import's file between its preview and Confirm (ui/upload_store.py), removed by Confirm or once
                 it expired.
DashboardLayout  the widgets one person keeps on one dashboard, in their order (ui/dashboard/).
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


class PageWidth(models.TextChoices):
    CENTRED = "centred", _("Centred")
    FULL = "full", _("Full width")


class Shortcuts(models.TextChoices):
    ON = "on", _("On")
    OFF = "off", _("Off")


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
    # A record, the overview and settings: centred (blank: a record in a 1440 px box, the others 1280, as Stripe's),
    # or as wide as a list.
    page_width = models.CharField(_("page width"), max_length=8, choices=PageWidth.choices, blank=True)
    language = models.CharField(
        _("language"),
        max_length=15,
        blank=True,
        validators=[validate_language],
        help_text=_("Empty: the browser's language."),
    )
    # The single-key shortcuts (g then p, c then i, N, [, /); blank = on. "?" and ⌘K always work.
    shortcuts = models.CharField(_("keyboard shortcuts"), max_length=3, choices=Shortcuts.choices, blank=True)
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
    # Column names in the person's order (the first column stays first; names not here keep the admin's order).
    order = models.JSONField(_("column order"), default=list, blank=True)
    wrap = models.BooleanField(_("wrap cells"), default=False)
    updated_at = models.DateTimeField(_("last changed"), auto_now=True)

    class Meta:
        verbose_name = _("column choice")
        verbose_name_plural = _("column choices")
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(fields=["user", "page"], name="admin_portal_columns_once"),
        ]

    def __str__(self) -> str:
        return f"{self.user} {self.page}"


class SavedView(models.Model):
    """A view of one admin list that one person saved: its query string (search and filters, applied through the
    list's own ChangeList, as if typed in the address bar) and the list's own view it started from."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+", verbose_name=_("user")
    )
    # The list, e.g. "shop.order" (the model's label), as ColumnChoice.page.
    page = models.CharField(_("list"), max_length=100)
    name = models.CharField(_("name"), max_length=60)
    query = models.TextField(_("query"), blank=True, max_length=2000)
    # The id of the list's own view (QuickFilter) it was saved from, "" for none.
    base = models.CharField(_("based on"), max_length=60, blank=True)
    position = models.PositiveIntegerField(_("position"), default=0)
    created_at = models.DateTimeField(_("created"), default=timezone.now)

    class Meta:
        verbose_name = _("saved view")
        verbose_name_plural = _("saved views")
        ordering = ("position", "pk")
        indexes: ClassVar[list[models.Index]] = [models.Index(fields=["user", "page"], name="admin_portal_views_by_list")]

    def __str__(self) -> str:
        return self.name


class ExchangeUpload(models.Model):
    """An import's file, kept between the preview and Confirm (ui/data_exchange.py): in the database, so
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


class DashboardLayout(models.Model):
    """The widgets one person keeps on one dashboard (ui/dashboard/), in their order: a list of widget slugs, or
    {"slug", "span", "rows"} for a card they resized (ui/dashboard/layouts.py). No row: the dashboard's default
    widgets."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+", verbose_name=_("user")
    )
    # The dashboard, e.g. "home" (DashboardPage.dashboard, register_widget(page=...)).
    page = models.CharField(_("dashboard"), max_length=100)
    layout = models.JSONField(_("widgets"), default=list, blank=True)
    updated_at = models.DateTimeField(_("last changed"), auto_now=True)

    class Meta:
        verbose_name = _("dashboard layout")
        verbose_name_plural = _("dashboard layouts")
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(fields=["user", "page"], name="admin_portal_dashboard_once"),
        ]

    def __str__(self) -> str:
        return f"{self.user} {self.page}"
