"""A station owner reviewed one of its stations: saved its details, or confirmed they are correct ("Datele sunt
corecte"). Until it has, the station needs its review (services/station_reviews.py): My stations' "To review" tab
and count, the station page's banner, Home's card. Kept, never changed: who and when."""
from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class StationReviewKind(models.TextChoices):
    SAVED = 'saved', _('Details saved')
    CONFIRMED = 'confirmed', _('Confirmed as correct')


class StationReview(models.Model):
    agreement = models.ForeignKey(
        'radio_crestin.Agreement', verbose_name=_("Agreement"), on_delete=models.PROTECT,
        related_name='station_reviews',
    )
    station = models.ForeignKey(
        'radio_crestin.Stations', verbose_name=_("Station"), on_delete=models.CASCADE, related_name='owner_reviews',
    )
    kind = models.CharField(_("Review"), max_length=16, choices=StationReviewKind.choices)
    email = models.CharField(
        _("Account email"), max_length=254, blank=True, default='',
        help_text=_("The partner's address when it reviewed the station (kept if its login is deleted)."),
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name=_("Account"), on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+',
    )
    ip = models.GenericIPAddressField(_("IP"), null=True, blank=True)
    user_agent = models.CharField(_("User agent"), max_length=300, blank=True, default='')
    session_id = models.CharField(_("Browser session"), max_length=64, blank=True, default='')
    created_at = models.DateTimeField(_("Reviewed at"), auto_now_add=True, db_index=True)

    class Meta:
        db_table = 'partner_station_reviews'
        verbose_name = _("station review")
        verbose_name_plural = _("station reviews")
        ordering = ('-created_at', '-pk')
        indexes = [models.Index(fields=['station', 'agreement'], name='partner_station_review_idx')]

    def __str__(self):
        return f'{self.station} · {self.get_kind_display()}'
