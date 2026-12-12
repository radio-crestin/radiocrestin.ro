from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _
from django.core.validators import MinValueValidator, MaxValueValidator

# The longest station reply (as the longest review message).
MAX_STATION_REPLY_LENGTH = 2000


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

    email = models.EmailField(
        _("Reviewer's email"), max_length=254, blank=True, default='',
        help_text=_("Optional and private: kept only to email the reviewer the station's reply. Never served."),
    )

    # The station's public reply, written by its owner in the partner portal (partners app). Staff can hide it.
    station_reply = models.TextField(_("Station reply"), max_length=MAX_STATION_REPLY_LENGTH, blank=True, default='')
    station_reply_at = models.DateTimeField(_("Replied at"), null=True, blank=True,
                                            help_text=_("When the reply was written or last edited."))
    station_reply_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name=_("Replied by"), on_delete=models.SET_NULL, null=True, blank=True,
        related_name='review_replies',
    )
    station_reply_hidden_at = models.DateTimeField(
        _("Reply hidden at"), null=True, blank=True,
        help_text=_("Set when staff hide the reply: the API and the apps show none while it is."),
    )
    station_reply_emailed_at = models.DateTimeField(
        _("Reply emailed at"), null=True, blank=True,
        help_text=_("When the reviewer was last emailed the reply (10 minutes after it was written; one reply email a "
                    "day per address)."),
    )
    owner_opened_at = models.DateTimeField(
        _("Opened by the station's owner at"), null=True, blank=True,
        help_text=_("When the station's owner first opened the review in the admin; empty: not yet (it counts in "
                    "their Reviews badge)."),
    )

    class Meta:
        managed = True
        verbose_name = _("review")
        verbose_name_plural = _("reviews")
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

    @property
    def public_reply(self) -> str:
        """The reply the API serves: none while staff hide it."""
        return '' if self.station_reply_hidden_at else self.station_reply

    def __str__(self):
        station_title = self.station.title if self.station else "Unknown"
        song_info = f" - {self.song}" if self.song else ""
        return f"{self.ip_address} - {station_title}{song_info} - {self.stars} stars"
