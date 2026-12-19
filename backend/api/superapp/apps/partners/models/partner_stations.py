"""A station as its owner sees it in the admin ("My stations"): a proxy, so the partner's admin is its own and the
staff's Stations admin stays as it is."""
from django.utils.translation import gettext_lazy as _

from superapp.apps.radio_crestin.models import Stations


class PartnerStation(Stations):
    class Meta:
        proxy = True
        verbose_name = _("my station")
        verbose_name_plural = _("my stations")
