"""A partner deletes its account ("Delete account" in My account, views/account.py): in one transaction, the decision
("Account deleted"); a declining answer (the agreement declined: a station owner's stations shown nowhere, a
producer's songs no longer in the catalogue); every station of the owner disabled; the login deleted; a new code, so
every link mailed so far stops working. The owner, the agreement, its answers and its decisions stay, as evidence for
the App Store and for disputes. Then the partner's confirmation, the team's email and the staff's notification.

Until 2026-12-11 partners left by rejecting the terms, with the same effects: those decisions ("Rejected") stay as
they were."""
import logging
from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import transaction
from django.db.models import Q
from django.urls import reverse

from superapp.apps.radio_crestin.models import Decision
from superapp.apps.radio_crestin.services import agreements as rc, station_platforms
from superapp.apps.radio_crestin.services.agreements import Answer

from ..models import PartnerAccount, TermsDecision
from . import answers, terms
from .evidence import Evidence

logger = logging.getLogger(__name__)

REPRESENTATIVE = ('representative_name', 'representative_role', 'representative_phone')


@dataclass(frozen=True)
class Left:
    decision: TermsDecision
    email: str
    station_titles: list[str]


def delete_account(account: PartnerAccount, evidence: Evidence) -> Left:
    agreement = account.agreement
    accepted = terms.accepted_decision(agreement)
    # The version it was asked about or stands on; the newest may be one it was never told about (quiet).
    version = terms.pending(agreement) or (accepted.terms_version if accepted else terms.current(agreement.kind))
    email = account.user.email or ''
    with transaction.atomic():
        decision = terms.record_account_deletion(agreement, version, evidence)
        legal = answers.legal_values(agreement)
        answer = Answer(decision=Decision.DECLINE, session_id=evidence.session_id)
        answer.values = {
            **{name: '' for name in rc.OWNER_FIELDS},
            **{name: legal.get(name, '') for name in REPRESENTATIVE},
            'name': agreement.owner.name if agreement.owner_id else agreement.title,
            'decline_reason': 'Și-a șters contul în portalul partenerilor.',
        }
        rc.record(agreement, answer, ip=evidence.ip, country_code=evidence.country_code,
                  user_agent=evidence.user_agent)
        stations = list(agreement.owner.stations.filter(disabled=False)) if agreement.owner_id else []
        for station in stations:
            station.disabled = True
            station.save(update_fields=['disabled'])
            station_platforms.refresh(station)
        account.user.delete()  # the PartnerAccount goes with it; the decision keeps the address
        # Every link mailed so far stops working: only a new request email (staff) carries the new one.
        rc.regenerate_code(agreement)
    logger.info('Agreement %s deleted its account; %d stations disabled', agreement.pk, len(stations))
    return Left(decision, email, [station.title for station in stations])


def staff_to_tell():
    """Who may change agreements: staff told in the admin's bell."""
    permission = Permission.objects.filter(content_type__app_label='radio_crestin', codename='change_agreement').first()
    found = Q(is_superuser=True)
    if permission is not None:
        found |= Q(user_permissions=permission) | Q(groups__permissions=permission)
    staff = get_user_model().objects.filter(is_active=True, is_staff=True, partner_account__isnull=True)
    return staff.filter(found).distinct()


def tell_staff(left: Left):
    from django.utils.translation import gettext as _

    from superapp.apps.admin_portal.notifications import Kind, Level, notify

    agreement = left.decision.agreement
    count = len(left.station_titles)
    body = (_('Its %(count)d stations were disabled and its login deleted.') % {'count': count} if count
            else _('Its login was deleted.'))
    try:
        notify(staff_to_tell(), (_('%(name)s deleted its account') % {'name': str(agreement)})[:140], body=body,
               kind=Kind.ACTION_REQUIRED, level=Level.WARNING,
               link=reverse('admin:radio_crestin_agreement_change', args=(agreement.pk,)))
    except Exception as error:  # the deletion stands; the bell is a convenience
        logger.error('Could not notify staff that agreement %s deleted its account: %s', agreement.pk, error)
