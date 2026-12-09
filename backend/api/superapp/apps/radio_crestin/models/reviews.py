from django.db import models
from django.utils.translation import gettext_lazy as _
from django.core.validators import MinValueValidator, MaxValueValidator


class Reviews(models.Model):
    """
    Model for user reviews of radio stations.
    Reviews are unique per (station, ip_address, song). A user can leave one review
    per station without a song, and one review per station+song combination.
    """
    created_at = models.DateTimeField(_("Created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("Updated at"), auto_now=True)

    user = models.ForeignKey(
        'radio_crestin.AppUsers',
        verbose_name=_("App User"),
        on_delete=models.SET_NULL,
        related_name='radio_reviews',
        blank=True,
        null=True
    )

    station = models.ForeignKey(
        'Stations',
        verbose_name=_("Station"),
        on_delete=models.CASCADE,
        related_name='reviews'
    )

    song = models.ForeignKey(
        'Songs',
        verbose_name=_("Song"),
        on_delete=models.SET_NULL,
        related_name='reviews',
        blank=True,
        null=True,
        help_text=_("Optional song being reviewed. If set, allows a separate review per song.")
    )
    # A song review whose song was deleted keeps what was reviewed, until a song of that name is back.
    song_title = models.CharField(
        _("Song title reviewed"), max_length=500, blank=True, default='', db_default='',
        help_text=_("The reviewed song's title, kept when its song was deleted (the catalogue was rebuilt on "
                    "December 9, 2026); the review joins the song of that name when it is played again."),
    )
    song_artist = models.CharField(_("Song artist reviewed"), max_length=500, blank=True, default='', db_default='')

    ip_address = models.GenericIPAddressField(
        _("IP Address"),
        help_text=_("IP address of the reviewer"),
        default='0.0.0.0'  # Default for migration, will be overwritten on upsert
    )

    user_identifier = models.CharField(
        _("User Identifier"),
        max_length=255,
        blank=True,
        null=True,
        help_text=_("Unique identifier sent by the client (e.g., device ID, anonymous ID)")
    )

    stars = models.IntegerField(
        _("Stars"),
        validators=[MinValueValidator(0), MaxValueValidator(5)]
    )

    message = models.TextField(_("Message"), blank=True, null=True)
    verified = models.BooleanField(_("Verified"), default=True)

    class Meta:
        managed = True
        verbose_name = _("Review")
        verbose_name_plural = _("Reviews")
        db_table = 'reviews'
        ordering = ('-created_at',)
        constraints = [
            models.UniqueConstraint(
                fields=['station', 'ip_address'],
                name='unique_review_station_ip_no_song',
                condition=models.Q(song__isnull=True, song_title='')
            ),
            models.UniqueConstraint(
                fields=['station', 'ip_address', 'song'],
                name='unique_review_station_ip_song',
                condition=models.Q(song__isnull=False)
            ),
        ]
        indexes = [
            models.Index(fields=['station', 'ip_address']),
            models.Index(fields=['user_identifier']),
            models.Index(fields=['song']),
            models.Index(fields=['created_at'], name='reviews_created_at_idx'),
        ]

    def __str__(self):
        station_title = self.station.title if self.station else "Unknown"
        song_info = f" - {self.song}" if self.song else ""
        return f"{self.ip_address} - {station_title}{song_info} - {self.stars} stars"
