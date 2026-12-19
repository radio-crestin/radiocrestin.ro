from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ...package import here
from .settings_group import SettingsGroup

BACKEND = here(".settings_groups.mail.EmailBackend")


class MailSettings(SettingsGroup):
    """The SMTP relay every mail of the project goes through, while the project sends mail with the settings
    groups' backend (``EMAIL_BACKEND``, the default unless the project or another app sets its own).

    Only a superuser changes it (``may_change``): whoever sets the relay or the sender receives every mail of the
    project, every account's password-reset links, sign-in codes and invites included. The change permission alone,
    which roles such as "*.change_*" hand out, shows the group read only, without its test mail. An approval handler
    (``SUPERAPP_SETTINGS_CHANGES``) doesn't open it to other staff: the page refuses their save before it reaches the
    handler."""

    settings_key = "mail"
    settings_label = _("Mail")
    settings_description = _("The SMTP relay the project's mails go through")
    settings_section = _("Integrations")
    settings_section_order = 50
    settings_order = 10
    settings_icon = "mail"
    secret_fields = ("password",)
    secret_destinations = {"password": ("host", "port", "security")}
    audit_values = ("enabled", "host", "port", "security", "username", "from_address")
    settings_fieldsets = (
        (_("Relay"), {"fields": ("enabled", "host", "port", "security"),
                      "description": _("The SMTP server every mail of the project goes through.")}),
        (_("Sign-in"), {"fields": ("username", "password"),
                        "description": _("What the relay asks for, if anything. A saved password is never shown, and "
                                         "is removed when the server, port or encryption changes.")}),
        (_("Sender"), {"fields": ("from_address",), "description": _("The address people see the mail come from.")}),
    )  # fmt: skip

    enabled = models.BooleanField(
        _("Send mail through this relay"),
        default=False,
        help_text=_("Off: mail goes out the way the project's settings say."),
    )
    host = models.CharField(_("Server"), max_length=253, blank=True, default="")
    port = models.PositiveIntegerField(
        _("Port"), default=587, validators=[MinValueValidator(1), MaxValueValidator(65535)]
    )
    security = models.CharField(
        _("Encryption"),
        max_length=8,
        default="starttls",
        choices=[("starttls", _("STARTTLS (port 587)")), ("tls", _("TLS (port 465)")), ("none", _("None"))],
    )
    username = models.CharField(_("User name"), max_length=254, blank=True, default="")
    # Stored as typed (the relay needs it back): protect the database and its backups like the project's other secrets.
    password = models.CharField(_("Password"), max_length=512, blank=True, default="")
    from_address = models.EmailField(
        _("Sender address"),
        blank=True,
        default="",
        help_text=_("Every mail is sent from this address. Empty: the sender each mail names."),
    )

    class Meta(SettingsGroup.Meta):
        verbose_name = _("mail settings")
        verbose_name_plural = _("mail settings")

    @classmethod
    def may_change(cls, user: Any) -> bool:
        return bool(user.is_superuser and super().may_change(user))

    @classmethod
    def is_shown(cls) -> bool:
        """Only while the project sends mail through this group (another EMAIL_BACKEND never reads it)."""
        return getattr(settings, "EMAIL_BACKEND", "") == BACKEND

    def state(self) -> str:
        return str(_("On") if self.enabled else _("Off"))

    def clean(self) -> None:
        super().clean()
        if self.enabled and not self.host:
            raise ValidationError({"host": _("Name the relay's server to send mail through it.")})
