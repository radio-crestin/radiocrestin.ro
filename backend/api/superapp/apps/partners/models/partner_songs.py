"""A song as a station owner sees it in the admin ("Songs": the songs its stations played): a proxy, so the partner's
admin is its own and the staff's Songs admin stays as it is."""
from django.utils.translation import gettext_lazy as _

from superapp.apps.radio_crestin.models import Songs


class PartnerSong(Songs):
    class Meta:
        proxy = True
        verbose_name = _("song")
        verbose_name_plural = _("songs")
