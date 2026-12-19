from django.db import models
from django.utils.translation import gettext_lazy as _


class BackgroundVideoKind(models.TextChoices):
    FIREPLACE = 'fireplace', _('Fireplace')
    RAIN = 'rain', _('Rain')
    SNOW = 'snow', _('Snow')
    CANDLES = 'candles', _('Candles')
    SEA = 'sea', _('Sea')
    FOREST = 'forest', _('Forest')


class BackgroundVideo(models.Model):
    """A looping video the TV apps can show behind the player instead of the pictures, with its sound.

    The apps load the enabled ones from /api/v1/background-videos/. A listener who turns on "Șemineu" in the
    TV app's settings sees the first fireplace (by Order) behind the station list, the station page and the
    resting screen, muted, and hears its sound loop softly under the radio, only while the radio plays.

    Newer apps stream the HLS at once and meanwhile download the quality that fits the TV, then loop that
    file; older ones download `video_url` first. Our bucket's files reach every app through our CDN.
    """

    slug = models.SlugField(
        _("Slug"), max_length=80, unique=True,
        help_text=_("A stable name for the seed and the apps' cache, e.g. fireplace-hearth."),
    )
    title = models.CharField(_("Title"), max_length=200)
    kind = models.CharField(
        _("Kind"), max_length=20, choices=BackgroundVideoKind.choices, default=BackgroundVideoKind.FIREPLACE,
        db_index=True,
    )
    video_url = models.URLField(
        _("Video URL"), max_length=500,
        help_text=_("An MP4 every app version can download and loop (H.264, 1920×1080, no sound), whose end "
                    "runs seamlessly into its start."),
    )
    hls_url = models.URLField(
        _("HLS URL"), max_length=500, blank=True, default='',
        help_text=_("The HLS master playlist of the same loop in several qualities, for the apps that stream it."),
    )
    qualities = models.JSONField(
        _("Qualities"), default=list, blank=True,
        help_text=_("The HLS qualities, best first, each a file an app can download and loop: "
                    "[{name, url, width, height, codecs, bitrate, bytes}]."),
    )
    poster_url = models.URLField(
        _("Poster URL"), max_length=500, blank=True, default='',
        help_text=_("The video's first frame as a JPEG, shown while the video loads."),
    )
    sound_url = models.URLField(
        _("Sound URL"), max_length=500, blank=True, default='',
        help_text=_("An optional ambient sound loop (AAC or MP3), e.g. a fire crackling, played softly under the radio."),
    )
    author = models.CharField(_("Author"), max_length=200, blank=True, default='')
    source_url = models.URLField(
        _("Video source page"), max_length=500, blank=True, default='',
        help_text=_("The video's page where it was found (e.g. on Pexels)."),
    )
    sound_source_url = models.URLField(_("Sound source page"), max_length=500, blank=True, default='')
    license_note = models.TextField(
        _("License"), blank=True, default='',
        help_text=_("Under which license the video and the sound may be used, and what was changed."),
    )
    enabled = models.BooleanField(_("Enabled"), default=True, db_index=True)
    order = models.PositiveIntegerField(_("Order"), default=0, help_text=_("Lower comes first."))
    created_at = models.DateTimeField(_("Created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("Updated at"), auto_now=True)

    class Meta:
        managed = True
        db_table = 'background_videos'
        ordering = ('order', 'id')
        verbose_name = _("Background video")
        verbose_name_plural = _("Background videos")

    def __str__(self):
        return self.title
