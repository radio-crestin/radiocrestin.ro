from django.db import models
from django.utils.translation import gettext_lazy as _

from superapp.apps.storage.config import get_public_storage
from .on_demand import on_demand_field


class Artists(models.Model):
    created_at = models.DateTimeField(_("Created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("Updated at"), auto_now=True)
    name = models.TextField(_("Name"))
    thumbnail = models.ImageField(
        _("Thumbnail"),
        storage=get_public_storage,
        upload_to='artists/',
        blank=True,
        null=True,
    )
    thumbnail_url = models.URLField(_("Thumbnail URL"), blank=True, null=True)
    dirty_metadata = models.BooleanField(_("Dirty Metadata"), default=False, help_text=_("Created from automatic metadata scraping (eligible for cleanup)"))
    on_demand = on_demand_field()
    # The name without case, diacritics, punctuation, "feat." and joining words, its words in alphabetical
    # order: artists with the same key are one (services/song_variants.py merges them).
    key = models.CharField(_("Key"), max_length=300, blank=True, default='', db_default='', db_index=True,
                           editable=False)

    class Meta:
        managed = True
        verbose_name = _("artist")
        verbose_name_plural = _("artists")
        db_table = 'artists'
        unique_together = (('name',),)
        ordering = ('name',)

    def __str__(self):
        return self.name or f"no name - id: {self.id}"

    def save(self, *args, **kwargs):
        from ..services.song_variants import artist_key
        if self.thumbnail:
            self.thumbnail_url = self.thumbnail.url
        self.key = artist_key(self.name)
        update_fields = kwargs.get('update_fields')
        if update_fields is not None and 'name' in update_fields:
            kwargs['update_fields'] = {*update_fields, 'key'}
        super(Artists, self).save(*args, **kwargs)
