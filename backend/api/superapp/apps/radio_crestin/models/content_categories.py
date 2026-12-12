from django.db import models
from django.utils.translation import gettext_lazy as _


class ContentCategory(models.Model):
    """A mood or theme (Christmas, Praise, Calm, ...) given to songs and to the TV background pictures.

    One vocabulary for both, so they can match: while a song tagged "christmas" plays, the TV apps
    pick snowy pictures tagged "christmas" more often than the others.
    """

    slug = models.SlugField(
        _("Slug"), max_length=64, unique=True,
        help_text=_("What the apps match on: lowercase English (e.g. christmas). Don't change it once used."),
    )
    name = models.CharField(_("Name"), max_length=64, help_text=_("Shown in the admin, in English."))
    description = models.CharField(
        _("Description"), max_length=200, blank=True, default='',
        help_text=_("Which songs and pictures fit it, for the editors and the lyrics worker's AI."),
    )
    ordering = models.IntegerField(_("Ordering"), default=0)
    created_at = models.DateTimeField(_("Created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("Updated at"), auto_now=True)

    class Meta:
        managed = True
        db_table = 'content_categories'
        ordering = ('ordering', 'name')
        verbose_name = _("Category")
        verbose_name_plural = _("Categories")

    def __str__(self):
        return self.name
