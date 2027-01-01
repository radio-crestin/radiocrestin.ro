"""The A/B test of an announcement's notification: its variants, the test once it was sent, and which phone got what.

How a test works: backend/docs/push-ab-tests.md (services/announcement_push_test.py).
"""
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from ...storage.config import get_public_storage
from .announcement_categories import hex_color_validator
from .announcements import Announcement

MAX_VARIANTS = 10  # with A
ORIGINAL = 'A'


class AnnouncementPushVariant(models.Model):
    """Another version of an announcement's notification; what is empty is the same as the notification's own.

    Variant A is the notification itself: its row is made when the test is sent, for its numbers.
    """

    announcement = models.ForeignKey(
        Announcement, on_delete=models.CASCADE, related_name='push_variants', verbose_name=_("Announcement"))
    letter = models.CharField(_("Variant"), max_length=1, blank=True, default='')
    title = models.CharField(
        _("Notification title"), max_length=120, blank=True, default='', help_text=_("Empty: the same as variant A."))
    body = models.CharField(
        _("Notification text"), max_length=240, blank=True, default='', help_text=_("Empty: the same as variant A."))
    image = models.ImageField(
        _("Notification image"), storage=get_public_storage, upload_to='announcements/push/', blank=True, null=True,
        help_text=_("Empty: the same as variant A. Android shows it; iPhones show only the text."),
    )
    no_image = models.BooleanField(
        _("Without an image"), default=False, help_text=_("For when variant A has an image and this one shouldn't."))
    subtitle = models.CharField(
        _("Subtitle on iPhone"), max_length=120, blank=True, default='',
        help_text=_("A second bold line under the title, only on iPhones. Empty: the same as variant A."),
    )
    color = models.CharField(
        _("Accent color on Android"), max_length=7, blank=True, default='', validators=[hex_color_validator],
        help_text=_("Colors the app's small icon, such as #0F6E63. Empty: the same as variant A."),
    )

    # Written when the test is sent: exactly what the phones got (title, body, subtitle, image, color).
    content = models.JSONField(_("Sent content"), default=dict, blank=True, editable=False)
    sent_count = models.PositiveIntegerField(_("Phones"), default=0, editable=False)
    open_count = models.PositiveIntegerField(_("Opened"), default=0, editable=False)

    class Meta:
        managed = True
        db_table = 'announcement_push_variants'
        ordering = ('letter', 'id')
        verbose_name = _("notification variant")
        verbose_name_plural = _("notification variants")

    def __str__(self):
        return self.letter  # the change log stores it, so no language in it

    def get_inline_title(self):
        return _('Variant %(letter)s') % {'letter': self.letter}

    def clean(self):
        super().clean()
        if self.no_image and self.image:
            raise ValidationError({'no_image': _('Remove the image, or untick this.')})

    @property
    def open_rate(self):
        """Opened / phones in the test, or None before any got it."""
        return self.open_count / self.sent_count if self.sent_count else None


class AnnouncementPushTest(models.Model):
    """One announcement's A/B test, made when it is sent: a notification is tested once."""

    announcement = models.OneToOneField(
        Announcement, on_delete=models.CASCADE, related_name='push_test', verbose_name=_("Announcement"))
    percent = models.PositiveSmallIntegerField(_("Phones in the test (%)"))
    created_at = models.DateTimeField(_("Created at"), auto_now_add=True)
    queued_at = models.DateTimeField(
        _("Queued at"), null=True, blank=True, help_text=_("When its send was last handed to a worker."))
    sent_at = models.DateTimeField(_("Test sent at"), null=True, blank=True)
    winner = models.ForeignKey(
        AnnouncementPushVariant, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
        verbose_name=_("Winner"))
    decided_at = models.DateTimeField(_("Winner picked at"), null=True, blank=True)
    decided_by_staff = models.BooleanField(_("Picked by staff"), default=False)
    rest_sent_at = models.DateTimeField(_("Winner sent at"), null=True, blank=True)
    rest_sent_count = models.PositiveIntegerField(_("Winner sent to"), default=0)
    rest_open_count = models.PositiveIntegerField(_("Opened"), default=0)

    class Meta:
        managed = True
        db_table = 'announcement_push_tests'
        verbose_name = _("notification A/B test")
        verbose_name_plural = _("notification A/B tests")

    def __str__(self):
        return str(self.announcement)

    @property
    def has_rest(self) -> bool:
        """Whether some phones were left out of the test, to get the winner."""
        return self.percent < 100


class AnnouncementPushRecipient(models.Model):
    """A phone of an A/B test and the variant it got: a phone is in a test once (the unique constraint), so it can't
    get two variants or the same notification again. Deleted with the raw events; the counts stay on the variants.

    The phone is its device id, not its AppUsers row: that row is deleted after a week and made again when the app
    opens (tasks/delete_old_anonymous_users.py), which would make it a new phone in the middle of a test.
    """

    test = models.ForeignKey(
        AnnouncementPushTest, on_delete=models.CASCADE, related_name='recipients', verbose_name=_("A/B test"))
    variant = models.ForeignKey(
        AnnouncementPushVariant, on_delete=models.CASCADE, related_name='+', verbose_name=_("Variant"))
    device_id = models.CharField(_("Device ID"), max_length=512)
    platform = models.CharField(_("Platform"), max_length=32, blank=True, default='')
    token = models.TextField(_("FCM push token"))
    in_rest = models.BooleanField(_("Got the winner after the test"), default=False)
    sent_at = models.DateTimeField(
        _("Sent at"), null=True, blank=True, help_text=_("Set just before it is sent, so it is never sent twice."))
    failed = models.BooleanField(_("Not delivered"), default=False)
    opened_at = models.DateTimeField(_("Opened at"), null=True, blank=True)

    class Meta:
        managed = True
        db_table = 'announcement_push_recipients'
        verbose_name = _("A/B test phone")
        verbose_name_plural = _("A/B test phones")
        constraints = [
            models.UniqueConstraint(fields=['test', 'device_id'], name='announcement_push_recipient_once'),
        ]
        indexes = [
            # The phones still to send to, per variant.
            models.Index(fields=['variant', 'in_rest'], condition=models.Q(sent_at__isnull=True),
                         name='announcement_push_unsent_idx'),
        ]

    def __str__(self):
        return f'{self.variant} · {self.device_id}'
