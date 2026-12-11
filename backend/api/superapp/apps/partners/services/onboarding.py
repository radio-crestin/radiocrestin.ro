"""The first steps, in order, none skipped (the guard sends a partner to the one it is on):

1. the password: the account itself (the mailed link);
2. the owner: an organization or a person, and its details;
3. the representative: who agrees for an organization (a person represents itself: no step);
4. the terms, accepted by the representative or the person just named: the owner and the representative become
   the accepting answer then (the evidence, with the confirmations ticked). Until then they wait in
   PartnerAccount.draft.

Then, for a station owner, a guide through its stations, one at a time. It isn't forced: "Later" puts a station off,
and the Home page offers the ones not gone through (`stations_left`)."""
from django.db import transaction

from superapp.apps.radio_crestin.models import AgreementKind, OwnerType
from superapp.apps.radio_crestin.services import agreements as rc

from ..models import PartnerAccount
from . import accounts, answers, terms
from .evidence import Evidence

PASSWORD = 'password'
OWNER = 'owner'
REPRESENTATIVE = 'representative'
TERMS = 'terms'
STATIONS = 'stations'


def step(account: PartnerAccount) -> str | None:
    """The first step to do now; None once they are done (a partner that signed before has nothing to do)."""
    if terms.has_accepted(account.agreement) and answers.ownership_complete(account.agreement):
        accounts.mark_onboarded(account)
        return None
    draft = account.draft or {}
    if OWNER not in draft:
        return OWNER
    if needs_representative(draft[OWNER]) and REPRESENTATIVE not in draft:
        return REPRESENTATIVE
    return TERMS


def needs_representative(values: dict | None) -> bool:
    """Everyone but a person names a representative (not known yet: it may)."""
    return (values or {}).get('owner_type') != OwnerType.INDIVIDUAL


def values(account: PartnerAccount) -> dict:
    """The owner and the representative as the steps show them: what the partner gave so far, over what stands."""
    draft = account.draft or {}
    return {**answers.legal_values(account.agreement), **draft.get(OWNER, {}), **draft.get(REPRESENTATIVE, {})}


def save(account: PartnerAccount, part: str, given: dict):
    """A step's answers, kept until the terms. A person has no representative step: one given before goes."""
    draft = {**(account.draft or {}), part: given}
    if part == OWNER and not needs_representative(given):
        draft.pop(REPRESENTATIVE, None)
    account.draft = draft
    PartnerAccount.objects.filter(pk=account.pk).update(draft=draft)


def signer(account: PartnerAccount) -> dict:
    """Who accepts the terms: the representative named, or the person who owns it."""
    given = values(account)
    if not needs_representative(given):
        return {'name': given.get('legal_name', ''), 'role': '', 'owner': ''}
    return {'name': given.get('representative_name', ''), 'role': given.get('representative_role', ''),
            'owner': given.get('legal_name', '')}


def finish(account: PartnerAccount, version, evidence: Evidence, ticked: list[dict]):
    """The terms accepted: the decision, then the owner and the representative as the accepting answer (it carries
    this decision's confirmations; the signer gets a copy at the account's address)."""
    from ..forms import own_representative

    given = values(account)
    if not needs_representative(given):
        given.update(own_representative(given))
    with transaction.atomic():
        terms.accept(account.agreement, version, evidence, ticked)
        answers.save_ownership(account.agreement, given, evidence)
        account.draft = {}
        PartnerAccount.objects.filter(pk=account.pk).update(draft={})
        accounts.mark_onboarded(account)


def progress(account: PartnerAccount | None, agreement=None) -> list[tuple[str, bool]]:
    """For staff: each first step and whether it is done."""
    agreement = agreement or (account.agreement if account else None)
    if account is not None and step(account) is None:
        return [(PASSWORD, True), (OWNER, True), (REPRESENTATIVE, True), (TERMS, True)]
    draft = (account.draft or {}) if account is not None else {}
    owner = OWNER in draft
    return [
        (PASSWORD, account is not None),
        (OWNER, owner),
        (REPRESENTATIVE, owner and (REPRESENTATIVE in draft or not needs_representative(draft[OWNER]))),
        (TERMS, False),
    ]


# The stations guide ----------------------------------------------------------------------------------------

def guide_stations(account: PartnerAccount) -> list:
    """A station owner's stations, in their order; none for a producer."""
    if account.agreement.kind != AgreementKind.STATION:
        return []
    return list(rc.stations_of(account.agreement))


def stations_left(account: PartnerAccount) -> list:
    """The stations the guide hasn't gone through yet (neither saved nor put off)."""
    done = set(account.guided_stations or [])
    return [station for station in guide_stations(account) if station.pk not in done]


def mark_guided(account: PartnerAccount, station):
    guided = list(account.guided_stations or [])
    if station.pk not in guided:
        guided.append(station.pk)
        account.guided_stations = guided
        PartnerAccount.objects.filter(pk=account.pk).update(guided_stations=guided)
