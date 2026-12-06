from django.db import models
from django.utils.translation import gettext_lazy as _


class DailyVerse(models.Model):
    """A Bible verse the TV apps show as "Versetul zilei" (verse of the day).

    A verse with a date shows on that day (Romanian time); on the other days every app gets the
    same verse, picked from the enabled verses without a date. Served by /api/v1/daily-verse/.
    The dated ones come from versete-biblice.ro every morning (`services/daily_verse_sync.py`), so
    a reference is unique only among the verses without a date: a day may repeat one of them.
    """

    reference = models.CharField(_("Reference"), max_length=100, help_text=_('For example "Ioan 3:16".'))
    text = models.TextField(_("Text"))
    translation = models.CharField(
        _("Translation"), max_length=20, default='RCCV',
        help_text=_("RCCV: Romanian Corrected Cornilescu Version."),
    )
    date = models.DateField(
        _("Date"), null=True, blank=True, unique=True,
        help_text=_("Shows this verse on that day. Empty: it takes its turn among the verses without a date."),
    )
    image_url = models.URLField(
        _("Image URL"), max_length=500, blank=True, default='',
        help_text=_("Optional picture for this verse."),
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
        verbose_name = _("Daily verse")
        verbose_name_plural = _("Daily verses")

    def __str__(self):
        return self.reference
