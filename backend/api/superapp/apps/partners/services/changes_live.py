"""The partner hears when its changes are live (the user, 2026-12-19, RADIO-040's suggestion 5): staff apply the
changes of an answer (radio_crestin services/agreement_changes.py `apply`, from the agreement's "Review changes"),
and the partner's login gets one email for that apply, listing what changed, with each station's page on
radiocrestin.ro and the portal. Nothing applied, nothing sent; queued after the transaction commits, so the email
never goes for changes that weren't saved, and a failed email never undoes them (the task logs it)."""
import logging

from django.db import transaction
from django.utils import translation

from superapp.apps.radio_crestin.models import Agreement, Stations

from . import content_changes

logger = logging.getLogger(__name__)

OWNER = 'owner'  # agreement_changes.OWNER: the owner's public contacts
ARTWORK, REMOVE = 'artwork', 'remove'


def describe(change) -> dict:
    """What the email needs of an applied change (agreement_changes.Change), as plain data for the task; its words
    in Romanian, the email's language, whoever applied it."""
    with translation.override('ro'):
        return {'key': change.key, 'target': change.target, 'name': change.key.split(':', 1)[1],
                'label': str(change.label), 'group': str(change.group), 'value': str(change.proposed or '')}


def queue(agreement: Agreement, applied: list) -> bool:
    """One email for one apply, after the commit; False when nothing was applied."""
    if not applied:
        return False
    changes = [describe(change) for change in applied]

    def run():
        from ..tasks.changes_live import send_changes_live_email

        try:
            send_changes_live_email.delay(agreement.pk, changes)
        except Exception as error:  # the changes are live; the email is a courtesy
            logger.error('Could not queue the changes-live email for agreement %s: %s', agreement.pk, error)

    transaction.on_commit(run)
    return True


def email(agreement_id: int, changes: list[dict]) -> str:
    """The email to the owner's login: 'sent', or why not."""
    from . import emails

    agreement = Agreement.objects.select_related('owner').filter(pk=agreement_id).first()
    if agreement is None or agreement.owner_id is None or not changes:
        return 'nothing'
    account = content_changes.owner_login(agreement.owner)
    if account is None or not account.user.email:
        return 'off'
    ids = {int(change['target']) for change in changes if change['target'] != OWNER}
    stations = {str(station.pk): station for station in Stations.objects.filter(pk__in=ids)}
    emails.send(emails.changes_live(agreement, changes, stations, account))
    return 'sent'
