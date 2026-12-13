"""A station owner's articles and announcements as it sees them in the admin ("Articles", "Announcements"): proxies,
so the partner's admins are their own and the staff's Posts and Announcements admins stay as they are."""
from django.utils.translation import gettext_lazy as _

from superapp.apps.radio_crestin.models import Announcement, Posts


class PartnerPost(Posts):
    class Meta:
        proxy = True
        verbose_name = _("article")
        verbose_name_plural = _("articles")


class PartnerAnnouncement(Announcement):
    class Meta:
        proxy = True
        verbose_name = _("announcement")
        verbose_name_plural = _("announcements")
