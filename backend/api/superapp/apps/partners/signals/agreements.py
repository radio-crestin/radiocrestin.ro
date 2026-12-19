"""Agreements and station owners, for their partner login (services/accounts.py invite): made with the agreement,
made again or moved to the new address by a request email (`agreements.mark_sent` saves `last_sent_at`), and moved
when the owner's or the producer's address changes while the link wasn't used yet."""
from django.db.models.signals import post_save

from superapp.apps.radio_crestin.models import Agreement, StationOwner

from ..services import accounts

AGREEMENT_FIELDS = {'last_sent_at', 'send_to', 'owner'}


def _changes(update_fields, watched) -> bool:
    return update_fields is None or bool(watched & set(update_fields))


def agreement_saved(sender, instance: Agreement, created, update_fields=None, **kwargs):
    if created or _changes(update_fields, AGREEMENT_FIELDS):
        accounts.invite(instance)


def owner_saved(sender, instance: StationOwner, created, update_fields=None, **kwargs):
    if created or not _changes(update_fields, {'email'}):
        return
    agreement = Agreement.objects.select_related('owner').filter(owner=instance).first()
    if agreement is not None:
        accounts.invite(agreement)


post_save.connect(agreement_saved, sender=Agreement, dispatch_uid='partners-agreement-login')
post_save.connect(owner_saved, sender=StationOwner, dispatch_uid='partners-owner-login')
