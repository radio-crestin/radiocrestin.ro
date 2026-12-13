"""Notifications: the bell in the top bar, its panel and the Notifications page. Other apps tell people about
something with ``notify()``; nothing else makes them.

    from superapp.apps.admin_portal.notifications import Kind, notify

    notify(payout.owner, _("Payout failed"), body=_("The bank refused it."), kind=Kind.ACTION_REQUIRED,
           level="critical", link=reverse("admin:shop_payout_change", args=[payout.pk]))
    notify(User.objects.filter(groups__name="Finance"), _("Export ready"))  # a user, a queryset or a list of users

The functions: services.py; the bell's views, its poll and the URLs: views.py; the tables: models.py.
"""

from .models import Kind, Level
from .services import mark_read, notify, recent, unread_count

__all__ = ["Kind", "Level", "mark_read", "notify", "recent", "unread_count"]
