"""Notes on a record (ui/model_admin.py, `ui_notes = True`): what the team writes on a record page's "Recent
activity" ("+ Add note"), newest first, the newest pinned one as a yellow card at the top of the rail.

A note belongs to any record through a generic relation (its content type and its primary key as text, so any key
type fits), keeps its author (gone with their account: "A former member") and is written in plain text with
**bold** and _italic_ (`render_note`: escaped first, so nothing a person typed becomes HTML).
"""

from __future__ import annotations

import re
from typing import ClassVar

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.utils import timezone
from django.utils.html import escape
from django.utils.safestring import SafeString, mark_safe
from django.utils.translation import gettext_lazy as _

NOTE_MAX_LENGTH = 5000
_BOLD = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*")
_ITALIC = re.compile(r"(?<![\w*])_(?=\S)(.+?)(?<=\S)_(?![\w*])")


class NoteQuerySet(models.QuerySet["Note"]):
    def on(self, obj: models.Model) -> NoteQuerySet:
        """The notes of one record, newest first."""
        return self.filter(content_type=ContentType.objects.get_for_model(obj), object_id=str(obj.pk))


class Note(models.Model):
    content_type = models.ForeignKey(ContentType, verbose_name=_("record type"), on_delete=models.CASCADE)
    object_id = models.CharField(_("record ID"), max_length=100)
    record = GenericForeignKey("content_type", "object_id")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("author"),
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    body = models.TextField(_("note"), max_length=NOTE_MAX_LENGTH)
    pinned = models.BooleanField(_("pinned"), default=True, help_text=_("Shown at the top of the record's page."))
    created = models.DateTimeField(_("created"), default=timezone.now)

    objects = NoteQuerySet.as_manager()

    class Meta:
        verbose_name = _("note")
        verbose_name_plural = _("notes")
        ordering = ("-created", "-id")
        indexes: ClassVar[list[models.Index]] = [
            models.Index(fields=["content_type", "object_id", "-created"], name="admin_portal_note_record_idx"),
        ]

    def __str__(self) -> str:
        return self.body[:60]

    @property
    def author_name(self) -> str:
        if self.author is None:
            return str(_("A former member"))
        full = getattr(self.author, "get_full_name", lambda: "")()
        return full or str(self.author)

    @property
    def html(self) -> SafeString:
        return render_note(self.body)


def render_note(body: str) -> SafeString:
    """A note as HTML: its text escaped, **bold** and _italic_ marked, lines kept."""
    text = escape(body.strip())
    text = _BOLD.sub(r"<strong>\1</strong>", text)
    text = _ITALIC.sub(r"<em>\1</em>", text)
    return mark_safe(text.replace("\r\n", "\n").replace("\n", "<br>"))  # noqa: S308 - escaped above
