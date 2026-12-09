"""Keeps `Stations.platforms` current (services/station_platforms.py)."""
from django.db.models.signals import post_save
from django.dispatch import receiver

from ..models import Stations, StationPlatformSettings
from ..services import station_platforms


@receiver(post_save, sender=Stations)
def refresh_station_platforms(sender, instance, created=False, update_fields=None, **kwargs):
    # Its own save (update_fields={'platforms'}) and saves that don't touch "Hidden on" change nothing.
    if created or update_fields is None or 'hidden_platforms' in update_fields:
        station_platforms.refresh(instance)


@receiver(post_save, sender=StationPlatformSettings)
def refresh_all_station_platforms(sender, **kwargs):
    station_platforms.refresh_all()
