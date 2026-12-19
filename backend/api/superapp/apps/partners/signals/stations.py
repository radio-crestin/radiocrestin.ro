"""Stations, for their owner's "My stations" count (services/station_reviews.py count): counted again when one of
them is saved (enabled, disabled, given to an owner) or deleted, and both owners' when one changes owner."""
from django.db.models.signals import post_delete, post_save

from superapp.apps.radio_crestin.models import Stations
from superapp.apps.radio_crestin.services import station_owners

from ..services import reviews, station_reviews


def forget_count(sender, instance: Stations, **kwargs):
    station_reviews.forget(instance.owner_id)


post_save.connect(forget_count, sender=Stations, dispatch_uid='partners-station-saved')
post_delete.connect(forget_count, sender=Stations, dispatch_uid='partners-station-deleted')


def forget_owner_counts(sender, owner_ids=(), **kwargs):
    """Stations changed owner (radio_crestin services/station_owners.py moved): both owners count again, their
    reviews' too."""
    for owner_id in owner_ids:
        station_reviews.forget(owner_id)
        reviews.forget_unopened(owner_id)


station_owners.owners_changed.connect(forget_owner_counts, dispatch_uid='partners-station-owners-changed')
