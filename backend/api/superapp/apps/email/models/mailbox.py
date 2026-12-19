import uuid

from django.db import models
from django.utils.translation import gettext_lazy as _


class Connection(models.TextChoices):
    PLAIN = 'plain', _('Plain (no encryption)')
    SSL = 'ssl', _('SSL')
    TLS = 'tls', _('TLS/STARTTLS')


class Sending(models.TextChoices):
    TELNYX = 'telnyx', _('Telnyx')
    SMTP = 'smtp', _('SMTP')


class Receiving(models.TextChoices):
    TELNYX = 'telnyx', _('Telnyx')
    IMAP = 'imap', _('IMAP')
    NONE = 'none', _('Not received')


class Mailbox(models.Model):
    """An address the platform sends from and receives at, with the connector used for each."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    email = models.EmailField(_("email address"), unique=True)
    name = models.CharField(_("display name"), max_length=255, blank=True)
    is_active = models.BooleanField(_("is active"), default=True)
    is_default = models.BooleanField(
        _("sends the platform's emails"), default=False,
        help_text=_("Emails the platform sends from an address that is no mailbox go out from this one."),
    )
    sending = models.CharField(_("sends through"), max_length=10, choices=Sending.choices, default=Sending.TELNYX)
    receiving = models.CharField(
        _("receives through"), max_length=10, choices=Receiving.choices, default=Receiving.TELNYX,
    )
    forward_to = models.TextField(
        _("forward incoming emails to"), blank=True,
        help_text=_("Every email this mailbox receives is also forwarded to these addresses, one per line."),
    )
    telnyx_inbox_id = models.CharField(
        _("Telnyx inbox ID"), max_length=64, blank=True,
        help_text=_("Looked up from the address when empty."),
    )
    last_synced_at = models.DateTimeField(_("last synced at"), null=True, blank=True)

    smtp_connection_type = models.CharField(
        _("SMTP connection type"), max_length=10, choices=Connection.choices, default=Connection.SSL,
    )
    smtp_server = models.CharField(_("SMTP server"), max_length=255, blank=True)
    smtp_port = models.PositiveIntegerField(_("SMTP port"), default=465)
    smtp_username = models.CharField(_("SMTP username"), max_length=255, blank=True)
    smtp_password = models.CharField(_("SMTP password"), max_length=255, blank=True)

    imap_connection_type = models.CharField(
        _("IMAP connection type"), max_length=10, choices=Connection.choices, default=Connection.SSL,
    )
    imap_server = models.CharField(_("IMAP server"), max_length=255, blank=True)
    imap_port = models.PositiveIntegerField(_("IMAP port"), default=993)
    imap_username = models.CharField(_("IMAP username"), max_length=255, blank=True)
    imap_password = models.CharField(_("IMAP password"), max_length=255, blank=True)

    class Meta:
        verbose_name = _("mailbox")
        verbose_name_plural = _("mailboxes")
        ordering = ['email']

    def __str__(self):
        return f"{self.name} <{self.email}>" if self.name else self.email

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_default:  # one default mailbox
            Mailbox.objects.exclude(pk=self.pk).filter(is_default=True).update(is_default=False)

    @property
    def domain(self) -> str:
        return self.email.rsplit('@', 1)[-1].lower()

    def forward_addresses(self) -> list[str]:
        own = self.email.lower()
        addresses = (line.strip() for line in self.forward_to.replace(',', '\n').splitlines())
        return [address for address in addresses if address and address.lower() != own]
