import uuid

from django.conf import settings
from django.core.files.storage import default_storage, storages
from django.db import models
from django.utils.module_loading import import_string
from django.utils.translation import gettext_lazy as _


def attachment_storage():
    """SUPERAPP_EMAIL_STORAGE: a STORAGES alias, or the dotted path of a callable returning a storage."""
    name = getattr(settings, 'SUPERAPP_EMAIL_STORAGE', '')
    if not name:
        return default_storage
    return import_string(name)() if '.' in name else storages[name]


def _attachment_path(_instance, _filename):
    # A random name with no extension: nothing the sender chose reaches the storage path.
    return f'email/attachments/{uuid.uuid4().hex}'


class Attachment(models.Model):
    """A file sent or received with an email, kept as opaque bytes: never opened, converted or run."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    email = models.ForeignKey('email.Email', on_delete=models.CASCADE, related_name='attachments')
    file = models.FileField(_("file"), storage=attachment_storage, upload_to=_attachment_path, max_length=255)
    filename = models.CharField(_("file name"), max_length=255)
    content_type = models.CharField(_("declared type"), max_length=127, blank=True)
    size = models.PositiveIntegerField(_("size"), default=0)
    image_type = models.CharField(
        _("image type"), max_length=20, blank=True,
        help_text=_("Set only when the bytes are a PNG, JPEG, GIF or WebP image: only those are shown inline."),
    )
    content_id = models.CharField(_("content ID"), max_length=255, blank=True)
    is_inline = models.BooleanField(_("inline"), default=False)

    class Meta:
        verbose_name = _("attachment")
        verbose_name_plural = _("attachments")
        ordering = ['created_at']

    def __str__(self):
        return self.filename
