"""Copies a playlist item's remote thumbnail into our bucket when it is saved
(services/thumbnail_copies.py). The playlist update API saves items with
bulk_create, which sends no signal, and copies them itself."""
from django.db.models.signals import post_save
from django.dispatch import receiver

from ..models import StationPlaylistItems
from ..services.thumbnail_copies import copy_thumbnail_later


@receiver(post_save, sender=StationPlaylistItems)
def copy_playlist_item_thumbnail(sender, instance, **kwargs):
    copy_thumbnail_later(instance.thumbnail_url)
