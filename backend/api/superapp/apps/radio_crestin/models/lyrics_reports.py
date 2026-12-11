from django.core.cache import cache
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .songs import Songs
from .stations import Stations


# The admin's sidebar badge counts the open reports on every page: cached, and forgotten when one changes.
OPEN_COUNT_KEY = 'lyrics_reports:open_count'
OPEN_COUNT_SECONDS = 60


def open_reports_count() -> int:
    """How many reports wait to be checked."""
    return cache.get_or_set(
        OPEN_COUNT_KEY, lambda: LyricsReport.objects.filter(resolved=False).count(), OPEN_COUNT_SECONDS,
    )


def forget_open_reports_count():
    """A report came, went, or changed its status: the next count is read again."""
    cache.delete(OPEN_COUNT_KEY)


class LyricsReportReason(models.TextChoices):
    """What the listener picked in the app; the apps show these in their own words."""
    OTHER_SONG = 'other_song', _('The lyrics of another song')
    OUT_OF_SYNC = 'out_of_sync', _('Out of time with the singing')
    TYPOS = 'typos', _('Mistakes in the text')
    OTHER = 'other', _('Something else')


class LyricsReport(models.Model):
    """A listener's report that a song's lyrics are wrong, sent from an app while the song played.

    One per device and song: reporting the song again updates it, and opens it again once resolved.
    """

    song = models.ForeignKey(
        Songs, verbose_name=_("Song"), on_delete=models.CASCADE, related_name='lyrics_reports',
    )
    station = models.ForeignKey(
        Stations, verbose_name=_("Station"), on_delete=models.SET_NULL, null=True, blank=True,
        related_name='lyrics_reports', help_text=_("Where the listener heard the song."),
    )
    reason = models.CharField(_("Reason"), max_length=16, choices=LyricsReportReason.choices)
    message = models.CharField(_("Message"), max_length=500, blank=True, default='')

    # Who sent it
    device_id = models.CharField(_("Device ID"), max_length=128)
    platform = models.CharField(_("Platform"), max_length=32, blank=True, default='')
    app_version = models.CharField(_("App version"), max_length=32, blank=True, default='')
    ip = models.GenericIPAddressField(_("IP"), null=True, blank=True)

    resolved = models.BooleanField(
        _("Resolved"), default=False, db_index=True,
        help_text=_("The lyrics were checked: fixed, or found right."),
    )
    resolved_at = models.DateTimeField(_("Resolved at"), null=True, blank=True)

    created_at = models.DateTimeField(_("Created at"), auto_now_add=True)
    # The last time the device reported the song: a report sent again comes back to the top.
    reported_at = models.DateTimeField(_("Reported at"), default=timezone.now, db_index=True)

    class Meta:
        managed = True
        db_table = 'lyrics_reports'
        ordering = ('-reported_at',)
        verbose_name = _("Lyrics Report")
        verbose_name_plural = _("Lyrics Reports")
        constraints = [
            models.UniqueConstraint(fields=['song', 'device_id'], name='unique_lyrics_report_song_device'),
        ]

    def __str__(self):
        return f"{self.song} · {self.get_reason_display()}"

    def save(self, *args, **kwargs):
        # Stamped when it is resolved, cleared when it is opened again.
        if self.resolved and self.resolved_at is None:
            self.resolved_at = timezone.now()
        elif not self.resolved:
            self.resolved_at = None
        update_fields = kwargs.get('update_fields')
        if update_fields is not None and 'resolved' in update_fields:
            kwargs['update_fields'] = {*update_fields, 'resolved_at'}
        super().save(*args, **kwargs)
        forget_open_reports_count()

    def delete(self, *args, **kwargs):
        result = super().delete(*args, **kwargs)
        forget_open_reports_count()
        return result
