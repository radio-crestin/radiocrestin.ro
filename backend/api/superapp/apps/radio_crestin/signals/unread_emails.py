"""The sidebar's Email badge follows the inbox at once: a conversation saved (archived, moved, read, unread, new
mail synced) or deleted forgets the cached count (sidebar.UNREAD_EMAILS_KEY)."""
from django.core.cache import cache
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from superapp.apps.email.models import Thread

from ..sidebar import UNREAD_EMAILS_KEY


@receiver([post_save, post_delete], sender=Thread)
def forget_unread_emails_count(sender, **kwargs):
    cache.delete(UNREAD_EMAILS_KEY)
