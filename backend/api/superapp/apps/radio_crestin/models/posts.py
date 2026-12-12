from django.db import models
from django.utils.translation import gettext_lazy as _


class PostSource(models.TextChoices):
    FEED = 'feed', _('The station\'s RSS feed')
    OWNER = 'owner', _('Written by the station\'s owner')


class HiddenBy(models.TextChoices):
    OWNER = 'owner', _('The station\'s owner')
    STAFF = 'staff', _('The Radio Creștin team')


class Posts(models.Model):
    """A station's article: read from its RSS feed, or written by its owner in the partner admin. Its owner's
    changes reach it only once staff approve them (partners services/content_changes.py); from then on the feed
    reader leaves its title, text and date alone (`owner_edited_at`)."""

    created_at = models.DateTimeField(_("Created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("Updated at"), auto_now=True)
    title = models.TextField(_("Title"))
    link = models.TextField(_("Link"))
    description = models.TextField(_("Description"), null=True, blank=True)
    published = models.DateTimeField(_("Published"))
    station = models.ForeignKey('Stations', verbose_name=_("Station"), on_delete=models.CASCADE, related_name='posts')
    source = models.CharField(_("Source"), max_length=8, choices=PostSource.choices, default=PostSource.FEED)
    hidden = models.BooleanField(
        _("Hidden"), default=False,
        help_text=_("Not shown to listeners: hidden by the station's owner, or written by the owner and not "
                    "approved yet."),
    )
    hidden_by = models.CharField(
        _("Hidden by"), max_length=8, choices=HiddenBy.choices, blank=True, default='',
        help_text=_("Who hid it: the owner may show again only what it hid itself."),
    )
    owner_edited_at = models.DateTimeField(
        _("Owner's version approved at"), null=True, blank=True,
        help_text=_("Set when staff approve the owner's version: the feed reader no longer changes its title, "
                    "text or date."),
    )

    class Meta:
        managed = True
        verbose_name = _("post")
        verbose_name_plural = _("posts")
        db_table = 'posts'
        ordering = ('-published',)

    def __str__(self):
        return f"{self.station}-{self.title}"
