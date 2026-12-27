"""A station given to another owner (or to none), from its page, the agreement's or the owner's page: what hung on the
owner it left is handled (services/station_owners.py `moved`). Moves by queryset (`put_under`, `owner_for`) call it
themselves."""
from django.db.models.signals import post_save, pre_save

from ..models import Stations
from ..services import station_owners


def remember_owner(sender, instance: Stations, update_fields=None, **kwargs):
    # Only a save that may change the owner: a save within it (another receiver's `update_fields=['platforms']`)
    # keeps what the outer one read.
    if instance._state.adding or not instance.pk or (update_fields is not None and 'owner' not in update_fields):
        return
    instance._stored_owner_id = Stations.objects.filter(pk=instance.pk).values_list('owner_id', flat=True).first()
    instance._owner_checked = True


def owner_moved(sender, instance: Stations, created=False, **kwargs):
    if created or not getattr(instance, '_owner_checked', False):
        return
    instance._owner_checked = False
    before = instance._stored_owner_id
    if before != instance.owner_id:
        station_owners.moved([instance], {before, instance.owner_id})


pre_save.connect(remember_owner, sender=Stations, dispatch_uid='station-owner-remember')
post_save.connect(owner_moved, sender=Stations, dispatch_uid='station-owner-moved')
