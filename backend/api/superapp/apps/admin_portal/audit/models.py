"""The audit trail: who did what, when, from where. Append-only.

Rows are written by ``audit.services.record`` and never changed or deleted: the model refuses it, its queryset refuses
it, and on PostgreSQL a trigger refuses UPDATE and DELETE for everyone (migration 0002).
"""

from typing import ClassVar

from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class AppendOnlyError(RuntimeError):
    """Audit events can't be changed or deleted."""


class Result(models.TextChoices):
    SUCCESS = "success", _("Success")
    DENIED = "denied", _("Denied")
    FAILED = "failed", _("Failed")


class Category(models.TextChoices):
    CHANGE = "change", _("Change")  # an admin page added, changed or deleted a record
    ACTION = "action", _("Action")  # an admin action ran
    SIGN_IN = "sign_in", _("Sign-in")  # signed in or out, or a failed sign-in
    EXPORT = "export", _("Export")
    OTHER = "other", _("Other")  # what a project records itself


class AuditEventQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise AppendOnlyError(_("Audit events can't be changed."))

    def delete(self):
        raise AppendOnlyError(_("Audit events can't be deleted."))

    # QuerySet.delete() above refuses; Django's Collector deletes through _raw_delete.
    def _raw_delete(self, using):
        raise AppendOnlyError(_("Audit events can't be deleted."))


class AuditEvent(models.Model):
    at = models.DateTimeField(_("time"), default=timezone.now, db_index=True)
    # No database constraint and no cascade: deleting a user must neither delete nor update audit rows (the trigger
    # refuses both). actor_label keeps who it was.
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("user"),
        null=True,
        blank=True,
        on_delete=models.DO_NOTHING,
        db_constraint=False,
        related_name="+",
    )
    actor_label = models.CharField(_("actor"), max_length=254, blank=True)
    category = models.CharField(_("category"), max_length=20, choices=Category.choices, default=Category.OTHER)
    action = models.CharField(_("action"), max_length=150, db_index=True)
    object_type = models.CharField(_("object type"), max_length=100, blank=True)
    object_id = models.CharField(_("object ID"), max_length=100, blank=True)
    object_label = models.CharField(_("object"), max_length=255, blank=True)
    result = models.CharField(_("result"), max_length=10, choices=Result.choices, default=Result.SUCCESS)
    source_address = models.GenericIPAddressField(_("source address"), null=True, blank=True)
    details = models.JSONField(_("details"), default=dict, blank=True, encoder=DjangoJSONEncoder)

    objects = AuditEventQuerySet.as_manager()

    class Meta:
        verbose_name = _("audit event")
        verbose_name_plural = _("audit events")
        ordering = ("-at", "-id")
        # Read-only: no add, change or delete permissions exist.
        default_permissions = ("view",)
        permissions = (("export_auditevent", _("Can export the audit trail")),)
        indexes: ClassVar[list[models.Index]] = [
            models.Index(fields=["object_type", "object_id"], name="admin_portal_audit_object_idx"),
            models.Index(fields=["category", "-at"], name="admin_portal_audit_cat_idx"),
        ]

    def __str__(self) -> str:
        when = timezone.localtime(self.at).strftime("%Y-%m-%d %H:%M") if self.at else ""
        return f"{self.action} · {self.actor_label or '-'} · {when}"

    def save(self, *args, **kwargs) -> None:
        if not self._state.adding:
            raise AppendOnlyError(_("Audit events can't be changed."))
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AppendOnlyError(_("Audit events can't be deleted."))


class AuditOutbox(models.Model):
    """An event still to be forwarded to syslog / the SIEM (written only while forwarding is configured).

    Inserted in the same transaction as its event, so it becomes visible exactly when the event commits, and removed
    only after the forwarder sent it. Nothing is skipped: there is no cursor that a late commit could fall behind.
    """

    event = models.ForeignKey(AuditEvent, on_delete=models.DO_NOTHING, related_name="+")
    queued_at = models.DateTimeField(_("queued"), default=timezone.now)

    class Meta:
        verbose_name = _("audit event to forward")
        verbose_name_plural = _("audit events to forward")
        default_permissions = ()

    def __str__(self) -> str:
        return f"audit event {self.event_id}"
