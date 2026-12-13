"""What the bell shows: one row per person and message, and each person's choice per kind.

Notification              one message for one person: its kind, level, title, body, a link on this site, read or not.
                          Made only by ``notifications.notify()``; the bell, the panel and the page read it.
NotificationPreference    whether a person wants a kind in the app and by email (no row: in the app, not by email).
"""

from __future__ import annotations

from typing import Any, ClassVar

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Case, IntegerField, Q, Value, When
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext_lazy as _


class Kind(models.TextChoices):
    ACTION_REQUIRED = "action_required", _("Action required")
    UPDATE = "update", _("Update")


class Level(models.TextChoices):
    INFO = "info", _("Info")
    SUCCESS = "success", _("Success")
    WARNING = "warning", _("Warning")
    CRITICAL = "critical", _("Critical")


def is_same_site(link: str) -> bool:
    """A path on this site ("/portal/orders/12/"), never another host, a scheme of its own or "//host"."""
    return link.startswith("/") and url_has_allowed_host_and_scheme(link, allowed_hosts=None)


def validate_same_site_link(value: str) -> None:
    if value and not is_same_site(value):
        raise ValidationError(
            _("“%(value)s” is not a page of this site. Use a path such as /portal/orders/12/."),
            params={"value": value},
        )


class NotificationQuerySet(models.QuerySet):
    def for_user(self, user: Any) -> NotificationQuerySet:
        return self.filter(recipient=user)

    def unread(self) -> NotificationQuerySet:
        return self.filter(read_at__isnull=True)

    def of_kind(self, kind: str | None) -> NotificationQuerySet:
        """Only this kind (None or "": every kind)."""
        return self.filter(kind=kind) if kind else self

    def needing_action_first(self) -> NotificationQuerySet:
        """Unread "action required" ones on top, then newest first (DESIGN_SYSTEM.md §14)."""
        waiting = Case(
            When(kind=Kind.ACTION_REQUIRED, read_at__isnull=True, then=Value(0)),
            default=Value(1),
            output_field=IntegerField(),
        )
        return self.alias(waiting=waiting).order_by("waiting", "-created_at", "-id")

    def mark_read(self) -> int:
        """Mark the unread ones read now; how many were."""
        return self.unread().update(read_at=timezone.now())

    def counts(self) -> dict[str, int]:
        """How many there are of each kind and unread, in one query."""
        return self.aggregate(
            all=models.Count("id"),
            action_required=models.Count("id", filter=Q(kind=Kind.ACTION_REQUIRED)),
            update=models.Count("id", filter=Q(kind=Kind.UPDATE)),
            unread=models.Count("id", filter=Q(read_at__isnull=True)),
        )


class Notification(models.Model):
    """One message for one person. Create them with ``notifications.notify()``, never directly."""

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
        db_index=True,
        verbose_name=_("recipient"),
    )
    kind = models.CharField(_("kind"), max_length=20, choices=Kind.choices, default=Kind.UPDATE)
    level = models.CharField(_("level"), max_length=10, choices=Level.choices, default=Level.INFO)
    title = models.CharField(_("title"), max_length=140)
    body = models.TextField(_("body"), blank=True)
    link = models.CharField(
        _("link"),
        max_length=500,
        blank=True,
        validators=[validate_same_site_link],
        help_text=_("A page of this site the notification opens, e.g. /portal/orders/12/."),
    )
    created_at = models.DateTimeField(_("created"), default=timezone.now, db_index=True)
    read_at = models.DateTimeField(_("read"), null=True, blank=True)

    objects = NotificationQuerySet.as_manager()

    class Meta:
        verbose_name = _("notification")
        verbose_name_plural = _("notifications")
        ordering = ("-created_at", "-id")
        default_permissions = ("view",)
        indexes: ClassVar[list[models.Index]] = [
            models.Index(fields=["recipient", "read_at"], name="admin_porta_notif_unread"),
            models.Index(fields=["recipient", "-created_at"], name="admin_porta_notif_recent"),
        ]

    def __str__(self) -> str:
        return self.title

    @property
    def is_unread(self) -> bool:
        return self.read_at is None

    @property
    def safe_link(self) -> str:
        """The link, checked again as it is shown ("" when it isn't a page of this site)."""
        return self.link if self.link and is_same_site(self.link) else ""


class NotificationPreference(models.Model):
    """One person's choice for one kind. Email is only recorded: admin-portal sends no notification mail itself; a
    project that mails them reads ``services.preferences_of(user)``."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+", verbose_name=_("user")
    )
    kind = models.CharField(_("kind"), max_length=20, choices=Kind.choices)
    in_app = models.BooleanField(_("in the app"), default=True)
    email = models.BooleanField(_("by email"), default=False)

    class Meta:
        verbose_name = _("notification preference")
        verbose_name_plural = _("notification preferences")
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(fields=["user", "kind"], name="admin_portal_notification_pref_once"),
        ]

    def __str__(self) -> str:
        return f"{self.user} {self.kind}"
