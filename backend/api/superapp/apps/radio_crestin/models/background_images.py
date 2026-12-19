from django.db import models
from django.utils.translation import gettext_lazy as _

from .content_categories import ContentCategory


class TimeOfDay(models.TextChoices):
    DAY = 'day', _('Day')
    NIGHT = 'night', _('Night')
    ANY = 'any', _('Day and night')


class Season(models.TextChoices):
    ANY = 'any', _('Any season')
    WINTER = 'winter', _('Winter')
    SPRING = 'spring', _('Spring')
    SUMMER = 'summer', _('Summer')
    AUTUMN = 'autumn', _('Autumn')


class BackgroundImage(models.Model):
    """A picture the TV apps show full screen behind the player and in their screensaver.

    The apps load the enabled ones from /api/v1/background-images/, shuffle them and fade
    from one to the next: the night ones while it is dark outside, the day ones otherwise.
    While a song with categories plays, the pictures sharing one come up more often.
    Every app gets the pictures of the season and the "any season" ones, and a season with too few by day or
    by night borrows the best fitting ones of other seasons; newer apps 50 at a time
    (services/background_images.py).
    """

    image_url = models.URLField(
        _("Image URL"), max_length=500, unique=True,
        help_text=_("A large landscape picture. images.unsplash.com links get their size from the app."),
    )
    copy_url = models.URLField(
        _("Our copy"), max_length=500, blank=True, default='',
        help_text=_("The picture in our public bucket (up to 3840 px wide), served by our CDN; made "
                    "automatically. Empty: the apps get the image URL until it is copied."),
    )
    description = models.CharField(_("Description"), max_length=200, blank=True, default='')
    photographer = models.CharField(_("Photographer"), max_length=200, blank=True, default='')
    source_url = models.URLField(
        _("Source page"), max_length=500, blank=True, default='',
        help_text=_("The picture's page (e.g. on Unsplash), for its credit."),
    )
    time_of_day = models.CharField(
        _("Shown"), max_length=8, choices=TimeOfDay.choices, default=TimeOfDay.ANY,
        help_text=_("Night pictures (stars, dusk, aurora) show while it is dark outside, day ones otherwise."),
    )
    season = models.CharField(
        _("Season"), max_length=8, choices=Season.choices, default=Season.ANY, db_index=True,
        help_text=_("Shown only in its season (in Romania: winter December to February, spring March to May, "
                    "summer June to August, autumn September to November); \"Any season\" all year."),
    )
    categories = models.ManyToManyField(
        ContentCategory, verbose_name=_("Categories"), related_name='background_images', blank=True,
        db_table='background_image_categories',
        help_text=_("Moods it suits. While a song of the same category plays, the apps show it more often."),
    )
    enabled = models.BooleanField(_("Enabled"), default=True, db_index=True)
    created_at = models.DateTimeField(_("Created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("Updated at"), auto_now=True)

    class Meta:
        managed = True
        db_table = 'background_images'
        ordering = ('id',)
        verbose_name = _("background image")
        verbose_name_plural = _("background images")

    def __str__(self):
        return self.description or self.image_url
