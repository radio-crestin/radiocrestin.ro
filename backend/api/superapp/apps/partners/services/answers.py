"""What the portal saves, as the agreements' answers: every change is an `AgreementAnswer` (with a row per station)
recorded by radio_crestin's `agreements.record()`, exactly as the website's page did. Staff's "Review changes", the
evidence report and the team's email keep working unchanged.

The website's page sent the whole form each time; the portal changes one part (a station, the owner's contacts,
the owner's legal details), so each answer starts from what stands (`snapshot`): the last answer's values while
nobody reviewed them, else the stations' and the owner's own, then the part that changed.
"""
import logging

from django.db import transaction

from superapp.apps.radio_crestin.models import (
    LEGAL_FIELDS, Agreement, AgreementKind, ContactKind, ContactMessage, Decision, OwnerType, owner_type_of,
    Stations,
)
from superapp.apps.radio_crestin.models.contact_messages import CLOSED_STATUSES
from superapp.apps.radio_crestin.services import agreement_artwork, agreements as rc
from superapp.apps.radio_crestin.services.agreements import Answer, StationAnswer
from superapp.apps.radio_crestin.tasks.agreement_emails import send_agreement_answer_emails

from . import terms
from .evidence import Evidence

logger = logging.getLogger(__name__)

PRODUCER_PUBLIC = ('name', 'website', 'public_email', 'catalogue')
# The owner's (or producer's) details the ownership step asks for; the representative's too unless an individual.
REQUIRED = rc.OWNER_ACCEPT_REQUIRED
ENTITY_REQUIRED = rc.ENTITY_REQUIRED
MAX_OPEN_NEW_STATIONS = rc.MAX_NEW_STATIONS


def _accepted_answer(agreement: Agreement):
    last = agreement.latest_answer
    return last if last is not None and last.decision == Decision.ACCEPT else None


def legal_values(agreement: Agreement) -> dict:
    """The owner's legal details and representative: the owner's (station owners), else the producer's last
    accepted answer's (one signed as a "company" reads as an organization)."""
    if agreement.owner_id:
        return {name: getattr(agreement.owner, name) for name in LEGAL_FIELDS}
    last = _accepted_answer(agreement)
    values = {name: getattr(last, name) if last else '' for name in LEGAL_FIELDS}
    return {**values, 'owner_type': owner_type_of(values['owner_type'])}


def ownership_complete(agreement: Agreement) -> bool:
    """The agreement stands accepted with its owner and representative identified."""
    if _accepted_answer(agreement) is None:
        return False
    values = legal_values(agreement)
    required = [*REQUIRED, *(() if values.get('owner_type') == OwnerType.INDIVIDUAL else ENTITY_REQUIRED)]
    return all(values.get(name) for name in required)


def _unreviewed(agreement: Agreement) -> bool:
    last = _accepted_answer(agreement)
    return last is not None and last.reviewed_at is None


def station_values(agreement: Agreement, station: Stations) -> dict:
    """A station's details as the portal shows them (its description, button and RSS feed too): waiting for review,
    else the station's."""
    rows = rc.answered_rows(agreement) if _unreviewed(agreement) else {}
    return rc.portal_station_values(station, rows, owner_contacts(agreement))


def pending_removal(agreement: Agreement, station: Stations) -> bool:
    if not _unreviewed(agreement):
        return False
    row = rc.answered_rows(agreement).get(station.pk)
    return bool(row and row.remove)


def owner_contacts(agreement: Agreement) -> dict:
    """The owner's public contacts: waiting for review, else the owner's."""
    last = _accepted_answer(agreement)
    if last is not None and last.reviewed_at is None and last.owner_contacts is not None:
        return {name: last.owner_contacts.get(name, '') for name in rc.OWNER_CONTACT_FIELDS}
    return {name: getattr(agreement.owner, name) or '' for name in rc.OWNER_CONTACT_FIELDS}


def producer_values(agreement: Agreement) -> dict:
    last = _accepted_answer(agreement)
    if last is not None:
        return {name: getattr(last, name) for name in PRODUCER_PUBLIC}
    values = rc.prefill(agreement)
    return {name: values.get(name, '') for name in PRODUCER_PUBLIC}


def snapshot(agreement: Agreement) -> Answer:
    """A new accepting answer holding what stands now, for a change to one part of it."""
    answer = Answer(decision=Decision.ACCEPT)
    answer.values = {**{name: '' for name in rc.OWNER_FIELDS}, **legal_values(agreement)}
    if agreement.kind == AgreementKind.PRODUCER:
        answer.values.update(producer_values(agreement))
        answer.keep_artwork = agreement_artwork.pending_answer(agreement) is not None
        return answer
    answer.owner_contacts = owner_contacts(agreement)
    unreviewed = _unreviewed(agreement)
    for station in rc.stations_of(agreement):
        keep = unreviewed and agreement_artwork.pending_station(agreement, station) is not None
        answer.stations.append(StationAnswer(station, station_values(agreement, station), keep_artwork=keep,
                                             remove=pending_removal(agreement, station)))
    return answer


def _record(agreement: Agreement, answer: Answer, evidence: Evidence, *, signer: bool = False):
    accepted = terms.accepted_decision(agreement)
    explicit = terms.accepted_decision(agreement, explicit=True)
    answer.consents = list(explicit.consents) if explicit else []
    answer.session_id = evidence.session_id
    stored = rc.record(agreement, answer, ip=evidence.ip, country_code=evidence.country_code,
                       user_agent=evidence.user_agent,
                       terms_version=accepted.terms_version.version if accepted else None)
    transaction.on_commit(lambda: _queue_emails(stored.pk, signer))
    return stored


def _queue_emails(answer_id: int, signer: bool):
    try:
        send_agreement_answer_emails.delay(answer_id, signer=signer)
    except Exception as error:  # the answer is stored; the emails are a convenience
        logger.error('Could not queue the emails for agreement answer %s: %s', answer_id, error)


# What the portal saves -------------------------------------------------------------------------------------

def save_ownership(agreement: Agreement, values: dict, evidence: Evidence):
    """The onboarding's last step: who owns it and who represents it, recorded as an accepting answer (the owner's
    details go into the owner at once, as the website's accept did). The signer gets a copy."""
    answer = snapshot(agreement)
    answer.values.update({name: values.get(name, '') for name in LEGAL_FIELDS})
    return _record(agreement, answer, evidence, signer=True)


def save_station(agreement: Agreement, station: Stations, values: dict, evidence: Evidence, *, artwork=None,
                 remove: bool = False):
    answer = snapshot(agreement)
    part = next(part for part in answer.stations if part.station.pk == station.pk)
    if remove:
        # Kept as it is now, as evidence of what we take out (as the website's page did).
        part.values, part.remove, part.artwork, part.keep_artwork = rc.station_values(station, {}), True, None, False
    else:
        part.values, part.remove = values, False
        if artwork is not None:  # a new logo, or False: the one waiting for review dropped
            part.artwork, part.keep_artwork = artwork or None, False
    return _record(agreement, answer, evidence)


def save_contacts(agreement: Agreement, contacts: dict, evidence: Evidence):
    answer = snapshot(agreement)
    answer.owner_contacts = {name: contacts.get(name, '') for name in rc.OWNER_CONTACT_FIELDS}
    return _record(agreement, answer, evidence)


def save_producer(agreement: Agreement, values: dict, evidence: Evidence, *, artwork=None):
    answer = snapshot(agreement)
    answer.values.update({name: values.get(name, '') for name in PRODUCER_PUBLIC})
    if artwork is not None:  # a new picture, or False: the one waiting for review dropped
        answer.artwork, answer.keep_artwork = artwork or None, False
    return _record(agreement, answer, evidence)


def open_new_stations(agreement: Agreement):
    """The stations the owner asked us to add that nobody closed yet."""
    if not agreement.owner_id:
        return ContactMessage.objects.none()
    return ContactMessage.objects.filter(station_owner=agreement.owner, kind=ContactKind.STATION).exclude(
        status__in=CLOSED_STATUSES).order_by('-created_at')


def can_ask_to_add(agreement: Agreement) -> bool:
    return agreement.owner_id is not None and open_new_stations(agreement).count() < MAX_OPEN_NEW_STATIONS


def ask_to_add(agreement: Agreement, result, evidence: Evidence):
    """A station to add: a "New station" contact message linked to the owner, kept in the answer (as today)."""
    answer = snapshot(agreement)
    answer.new_stations = [result]
    return _record(agreement, answer, evidence)

