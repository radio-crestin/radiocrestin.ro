"""A review as its station's owner sees it in the admin ("Reviews"): a proxy, so the partner's admin is its own and
the staff's Reviews admin stays as it is."""
from django.utils.translation import gettext_lazy as _

from superapp.apps.radio_crestin.models import Reviews


class PartnerReview(Reviews):
    class Meta:
        proxy = True
        verbose_name = _("station review")
        verbose_name_plural = _("station reviews")

    def __str__(self):
        # Never the reviewer's IP (the staff's Reviews names it).
        return _('%(stars)s-star review of %(station)s') % {'stars': self.stars, 'station': self.station.title}
