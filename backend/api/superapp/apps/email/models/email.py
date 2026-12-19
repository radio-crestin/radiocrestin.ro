import uuid

from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _


class Direction(models.TextChoices):
    INCOMING = 'incoming', _('Incoming')
    OUTGOING = 'outgoing', _('Outgoing')


class Status(models.TextChoices):
    DRAFT = 'draft', _('Draft')
    QUEUED = 'queued', _('Queued')
    SENDING = 'sending', _('Sending')
    SENT = 'sent', _('Sent')
    DELIVERED = 'delivered', _('Delivered')
    BOUNCED = 'bounced', _('Not delivered')
    FAILED = 'failed', _('Failed')
    RECEIVED = 'received', _('Received')


class Kind(models.TextChoices):
    NEW = '', _('New email')
    REPLY = 'reply', _('Reply')
    REPLY_ALL = 'reply_all', _('Reply all')
    FORWARD = 'forward', _('Forward')


class Email(models.Model):
    """One email: received, sent, or a draft. Its content is data only: never run, never a template."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    mailbox = models.ForeignKey(
        'email.Mailbox', on_delete=models.CASCADE, related_name='emails', verbose_name=_("mailbox"),
    )
    thread = models.ForeignKey(
        'email.Thread', on_delete=models.CASCADE, related_name='emails', null=True, blank=True,
        verbose_name=_("conversation"),
    )
    direction = models.CharField(_("direction"), max_length=10, choices=Direction.choices, default=Direction.OUTGOING)
    status = models.CharField(_("status"), max_length=10, choices=Status.choices, default=Status.DRAFT, db_index=True)
    kind = models.CharField(_("kind"), max_length=10, choices=Kind.choices, default=Kind.NEW, blank=True)
    parent = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
        verbose_name=_("replies to or forwards"),
    )

    message_id = models.CharField(_("message ID"), max_length=255, blank=True, db_index=True)
    in_reply_to = models.CharField(_("in reply to"), max_length=255, blank=True)
    references = models.TextField(_("references"), blank=True)
    provider_id = models.CharField(_("provider message ID"), max_length=64, blank=True, db_index=True)

    from_email = models.EmailField(_("from email"))
    from_name = models.CharField(_("from name"), max_length=255, blank=True)
    to_emails = models.JSONField(_("to"), default=list)
    cc_emails = models.JSONField(_("cc"), default=list, blank=True)
    bcc_emails = models.JSONField(_("bcc"), default=list, blank=True)
    reply_to_emails = models.JSONField(_("reply to"), default=list, blank=True)

    subject = models.CharField(_("subject"), max_length=255, blank=True)
    body_text = models.TextField(_("text"), blank=True)
    body_html = models.TextField(_("HTML"), blank=True)
    headers = models.JSONField(_("headers"), default=dict, blank=True)
    metadata = models.JSONField(_("metadata"), default=dict, blank=True)
    is_private = models.BooleanField(
        _("private"), default=False,
        help_text=_("Sign-in codes and links: the content is never shown and is deleted once sent."),
    )

    delivery = models.JSONField(_("delivery per recipient"), default=dict, blank=True)
    sent_at = models.DateTimeField(_("sent at"), null=True, blank=True)
    delivered_at = models.DateTimeField(_("delivered at"), null=True, blank=True)
    received_at = models.DateTimeField(_("received at"), null=True, blank=True)
    read_at = models.DateTimeField(_("read at"), null=True, blank=True)
    error_message = models.TextField(_("error message"), blank=True)
    error_code = models.CharField(_("error code"), max_length=50, blank=True)

    contact = models.ForeignKey(
        'email.Contact', on_delete=models.SET_NULL, related_name='emails', null=True, blank=True,
        verbose_name=_("contact"),
    )

    class Meta:
        verbose_name = _("email")
        verbose_name_plural = _("emails")
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['mailbox', 'provider_id'], condition=~Q(provider_id=''), name='email_unique_provider_id',
            ),
        ]

    def __str__(self):
        return f"{self.subject} ({self.get_direction_display()})"

    @property
    def other_reply_to(self) -> list[str]:
        """Reply-To addresses that differ from the sender: a reply goes there, so the inbox shows them."""
        return [address for address in self.reply_to_emails if address.lower() != self.from_email.lower()]

    @property
    def is_incoming(self) -> bool:
        return self.direction == Direction.INCOMING

    @property
    def is_draft(self) -> bool:
        return self.status == Status.DRAFT

    @property
    def recipients(self) -> list[str]:
        return [*self.to_emails, *self.cc_emails, *self.bcc_emails]
