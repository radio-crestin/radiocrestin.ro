"""Stations, for their owner's "My stations" count (services/onboarding.py stations_to_review): counted again when
one of them is saved (enabled, disabled, given to an owner) or deleted."""
from django.db.models.signals import post_delete, post_save

from superapp.apps.radio_crestin.models import Stations

from ..services import onboarding


def forget_count(sender, instance: Stations, **kwargs):
    onboarding.forget_to_review(instance.owner_id)


post_save.connect(forget_count, sender=Stations, dispatch_uid='partners-station-saved')
post_delete.connect(forget_count, sender=Stations, dispatch_uid='partners-station-deleted')
