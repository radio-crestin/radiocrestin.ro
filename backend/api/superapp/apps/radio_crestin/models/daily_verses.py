from django.db import models
from django.utils.translation import gettext_lazy as _


class DailyVerse(models.Model):
    """A Bible verse the TV apps show as "Versetul zilei" (verse of the day).

    A verse with a date shows on that day (Romanian time); on the other days every app gets the
    same verse, picked from the enabled verses without a date (`services/daily_verse.py`). Served
    by /api/v1/daily-verse/. The dated ones are the verses of the day Radio Crestin's WhatsApp groups
    get (resursecrestine.ro's feed), fetched every night at 01:00 (`services/daily_verse_sync.py`), so a
    reference is unique only among the verses without a date: a day may repeat one of them.
    """

    reference = models.CharField(_("Reference"), max_length=100, help_text=_('For example "Ioan 3:16".'))
    book = models.CharField(_("Book"), max_length=50, blank=True, default='')
    chapter = models.PositiveSmallIntegerField(_("Chapter"), null=True, blank=True)
    verse_start = models.PositiveSmallIntegerField(_("First verse"), null=True, blank=True)
    verse_end = models.PositiveSmallIntegerField(
        _("Last verse"), null=True, blank=True,
        help_text=_("Empty when the passage runs into the next chapter: the reference says where it ends."),
    )
    text = models.TextField(_("Text"))
    translation = models.CharField(
        _("Translation"), max_length=20, default='RCCV',
        help_text=_("RCCV: Romanian Corrected Cornilescu Version (our own verses). "
                    "Cornilescu: as resursecrestine.ro gives it (the dated verses)."),
    )
    date = models.DateField(
        _("Date"), null=True, blank=True, unique=True,
        help_text=_("Shows this verse on that day. Empty: it takes its turn among the verses without a date."),
    )
    source_url = models.URLField(
        _("Source"), max_length=300, blank=True, default='',
        help_text=_("Where the verse came from; empty for our own verses."),
    )
    image_url = models.URLField(
        _("Image URL"), max_length=500, blank=True, default='',
        help_text=_("Optional picture for this verse."),
    )
    image_copy_url = models.URLField(
        _("Our copy of the image"), max_length=500, blank=True, default='',
        help_text=_("The picture in our public bucket, served by our CDN; made automatically."),
    )
    enabled = models.BooleanField(_("Enabled"), default=True, db_index=True)
    created_at = models.DateTimeField(_("Created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("Updated at"), auto_now=True)

    class Meta:
        managed = True
        db_table = 'daily_verses'
        ordering = (models.F('date').asc(nulls_last=True), 'id')
        constraints = [
            models.UniqueConstraint(
                fields=['reference'], condition=models.Q(date__isnull=True),
                name='daily_verses_undated_reference_unique',
            ),
        ]
        verbose_name = _("daily verse")
        verbose_name_plural = _("daily verses")

    def __str__(self):
        return self.reference
