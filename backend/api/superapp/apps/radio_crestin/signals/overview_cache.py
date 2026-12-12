"""A save or delete of what an overview widget lists moves its topic's version (services/overview_cache.py), so
/portal/ shows the change at once instead of after the widget's timeout. Bulk updates send no signal: those widgets
keep their numbers a minute at most."""

from django.db.models.signals import post_delete, post_save

from ..models import Agreement, Announcement, ContactMessage, Reviews, Stations
from ..services import overview_cache

TOPICS = {
    Stations: overview_cache.STATIONS,
    ContactMessage: overview_cache.INBOX,
    Agreement: overview_cache.AGREEMENTS,
    Announcement: overview_cache.ANNOUNCEMENTS,
    Reviews: overview_cache.REVIEWS,
}


def bump_overview_version(sender, **kwargs):
    overview_cache.bump(TOPICS[sender])


for model in TOPICS:
    post_save.connect(bump_overview_version, sender=model, dispatch_uid=f'overview-version-save-{model.__name__}')
    post_delete.connect(bump_overview_version, sender=model, dispatch_uid=f'overview-version-delete-{model.__name__}')
