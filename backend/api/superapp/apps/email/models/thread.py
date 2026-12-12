import uuid

from django.db import models
from django.utils.translation import gettext_lazy as _


class Thread(models.Model):
    """A conversation: the emails of one mailbox that reply to each other."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    mailbox = models.ForeignKey(
        'email.Mailbox', on_delete=models.CASCADE, related_name='threads', verbose_name=_("mailbox"),
    )
    subject = models.CharField(_("subject"), max_length=255)
    subject_key = models.CharField(_("subject without Re:/Fwd:"), max_length=255, blank=True, db_index=True)
    participants = models.JSONField(_("participants"), default=list)
    contact = models.ForeignKey(
        'email.Contact', on_delete=models.SET_NULL, related_name='threads', null=True, blank=True,
        verbose_name=_("primary contact"),
    )
    snippet = models.CharField(_("snippet"), max_length=200, blank=True)
    unread_count = models.PositiveIntegerField(_("unread emails"), default=0)
    is_archived = models.BooleanField(_("is archived"), default=False)
    is_spam = models.BooleanField(_("is spam"), default=False)
    provider_thread_id = models.CharField(_("provider thread ID"), max_length=64, blank=True, db_index=True)
    metadata = models.JSONField(_("metadata"), default=dict, blank=True)
    last_message_at = models.DateTimeField(_("last message at"), null=True, blank=True, db_index=True)

    class Meta:
        verbose_name = _("conversation")
        verbose_name_plural = _("inbox")
        ordering = ['-last_message_at', '-created_at']

    def __str__(self):
        return self.subject or str(_("(no subject)"))
