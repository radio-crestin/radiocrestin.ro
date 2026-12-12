from django.db import models
from django.utils.translation import gettext_lazy as _

from .on_demand import on_demand_field


class YoutubeChannel(models.Model):
    """A YouTube channel whose upload is a song's recording (`SongRecording.channel`): who to ask
    before offering its songs on demand."""
    created_at = models.DateTimeField(_("Created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("Updated at"), auto_now=True)
    channel_id = models.CharField(_("YouTube channel id"), max_length=64, unique=True)
    title = models.TextField(_("Name"), blank=True, default='')
    handle = models.CharField(_("Handle"), max_length=128, blank=True, default='', help_text=_('As "@name".'))
    url = models.URLField(_("Link"), max_length=512, blank=True, default='')
    thumbnail_url = models.URLField(_("Picture"), max_length=1024, blank=True, default='')
    on_demand = on_demand_field()
    on_demand_note = models.TextField(
        _("Approval notes"), blank=True, default='',
        help_text=_("Who approved or refused, when and how (an e-mail, a contract)."),
    )

    class Meta:
        verbose_name = _("YouTube channel")
        verbose_name_plural = _("YouTube channels")
        db_table = 'youtube_channels'
        ordering = ('title',)

    def __str__(self):
        return self.title or self.handle or self.channel_id
