"""The terms partners accept: which version applies to whom, deciding, publishing a new one, the reminder and the
tacit acceptance.

A partner has accepted when its latest decision accepts. A newer published version is pending for it until it
decides; 30 days after publishing (`effective_at`) the daily task accepts it tacitly for every partner that hasn't
deleted its account (or, until 2026-12-11, rejected it). Every decision is a `TermsDecision` row, never changed or
deleted.

A version published quietly (`quiet`, for wording-only changes) concerns new partners only: whoever accepted an
earlier one isn't told, sees no banner and never accepts it tacitly, but stays on the version it accepted.
"""
from datetime import timedelta

from django.db import transaction
from django.db.models import OuterRef, Subquery
from django.utils import timezone

from superapp.apps.radio_crestin.models import Agreement, AgreementStatus

from ..models import (
    LEAVING, TACIT_DAYS, PartnerAccount, TermsDecision, TermsDecisionKind, TermsDecisionMethod, TermsVersion,
)
from .evidence import Evidence


class AlreadyPublished(Exception):
    pass


def current(kind: str) -> TermsVersion | None:
    """The newest published version of this kind: what a new partner accepts."""
    return TermsVersion.objects.published().filter(kind=kind).order_by('-published_at', '-pk').first()


def decisions(agreement: Agreement):
    return TermsDecision.objects.filter(agreement=agreement).select_related('terms_version').order_by(
        '-created_at', '-pk')


def latest_decision(agreement: Agreement) -> TermsDecision | None:
    return decisions(agreement).first()


def has_accepted(agreement: Agreement) -> bool:
    latest = latest_decision(agreement)
    return latest is not None and latest.decision == TermsDecisionKind.ACCEPT


def has_left(agreement: Agreement) -> bool:
    """Its latest decision deleted its account (or, before 2026-12-11, rejected the terms)."""
    latest = latest_decision(agreement)
    return latest is not None and latest.decision in LEAVING


def left_since_invited(agreement: Agreement) -> str:
    """How it left (TermsDecisionKind.ACCOUNT_DELETED, or REJECT before 2026-12-11) when nobody of the team invited
    it again since: a request email (or one counted as sent) after it lets its new link make a login again. '' when
    it didn't leave, or was invited since."""
    latest = latest_decision(agreement)
    if latest is None or latest.decision not in LEAVING:
        return ''
    if agreement.last_sent_at is not None and agreement.last_sent_at > latest.created_at:
        return ''
    return latest.decision


def accepted_decision(agreement: Agreement, explicit: bool = False) -> TermsDecision | None:
    """The acceptance that stands: the latest decision when it accepts (the latest explicit one, with `explicit`)."""
    latest = latest_decision(agreement)
    if latest is None or latest.decision != TermsDecisionKind.ACCEPT:
        return None
    if not explicit or latest.method == TermsDecisionMethod.EXPLICIT:
        return latest
    return decisions(agreement).filter(decision=TermsDecisionKind.ACCEPT, method=TermsDecisionMethod.EXPLICIT).first()


def pending(agreement: Agreement) -> TermsVersion | None:
    """A newer version than the one the partner accepted, not decided on yet. Quiet versions don't count: one
    published on top of a version still waiting leaves that one waiting."""
    latest = latest_decision(agreement)
    if latest is None or latest.decision != TermsDecisionKind.ACCEPT:
        return None
    newest = TermsVersion.objects.notifying().filter(kind=agreement.kind).order_by('-published_at', '-pk').first()
    if newest is None or newest.pk == latest.terms_version_id:
        return None
    if latest.terms_version.published_at and newest.published_at <= latest.terms_version.published_at:
        return None
    if TermsDecision.objects.filter(agreement=agreement, terms_version=newest).exists():
        return None
    return newest


def many_stations(agreement: Agreement) -> bool:
    return agreement.owner_id is not None and agreement.owner.stations.filter(disabled=False).count() > 1


def consents_for(agreement: Agreement, version: TermsVersion) -> list[dict]:
    """The confirmations this partner ticks, with the plural wording for an owner of several stations."""
    return version.consent_texts(many_stations(agreement))


def _decide(agreement, version, decision, method, evidence: Evidence | None, consents=()) -> TermsDecision:
    evidence = evidence or Evidence()
    return TermsDecision.objects.create(
        agreement=agreement, terms_version=version, decision=decision, method=method,
        email=evidence.email or _address(agreement), consents=list(consents),
        ip=evidence.ip, user_agent=evidence.user_agent[:300], session_id=evidence.session_id[:64],
        decided_by=evidence.user if getattr(evidence.user, 'pk', None) else None,
    )


def accept(agreement: Agreement, version: TermsVersion, evidence: Evidence, consents: list[dict]) -> TermsDecision:
    """An explicit acceptance, with the confirmations it ticked (their exact text)."""
    return _decide(agreement, version, TermsDecisionKind.ACCEPT, TermsDecisionMethod.EXPLICIT, evidence, consents)


def record_account_deletion(agreement: Agreement, version: TermsVersion, evidence: Evidence) -> TermsDecision:
    return _decide(agreement, version, TermsDecisionKind.ACCOUNT_DELETED, TermsDecisionMethod.EXPLICIT, evidence)


def _address(agreement: Agreement) -> str:
    account = PartnerAccount.objects.select_related('user').filter(agreement=agreement).first()
    if account is not None and account.user.email:
        return account.user.email
    from superapp.apps.radio_crestin.services import agreements

    return agreements.recipient(agreement)


def address_of(agreement: Agreement) -> str:
    """Where the terms emails go: the partner's login, else the agreement's address."""
    return _address(agreement)


# Who a new version concerns -------------------------------------------------------------------------------

def eligible(version: TermsVersion, at=None):
    """The agreements a version concerns: of its kind, not declined, whose latest decision accepts a version
    published before it, and that haven't decided on it. None for a version published quietly."""
    if version.quiet:
        return Agreement.objects.none()
    at = at or version.published_at or timezone.now()
    latest = TermsDecision.objects.filter(agreement=OuterRef('pk')).order_by('-created_at', '-pk')
    return (Agreement.objects.filter(kind=version.kind).exclude(status=AgreementStatus.DECLINED)
            .annotate(last_decision=Subquery(latest.values('decision')[:1]),
                      last_published=Subquery(latest.values('terms_version__published_at')[:1]))
            .filter(last_decision=TermsDecisionKind.ACCEPT, last_published__lt=at)
            .exclude(terms_decisions__terms_version=version)
            .select_related('owner').order_by('title'))


def publish(version: TermsVersion, quiet: bool = False) -> list[int]:
    """Publishes the version: it applies in 30 days. Returns the agreements to email (the caller queues them).
    `quiet`: it applies at once, to new partners only, and there is nobody to email."""
    with transaction.atomic():
        locked = TermsVersion.objects.select_for_update().get(pk=version.pk)
        if locked.published_at is not None:
            raise AlreadyPublished
        now = timezone.now()
        locked.quiet = quiet
        concerned = [agreement.pk for agreement in eligible(locked, at=now)]
        locked.published_at = now
        locked.effective_at = now if quiet else now + timedelta(days=TACIT_DAYS)
        locked.notified_at = None if quiet else now
        locked.save(update_fields=['published_at', 'effective_at', 'notified_at', 'quiet', 'updated_at'])
    for name in ('published_at', 'effective_at', 'notified_at', 'quiet'):
        setattr(version, name, getattr(locked, name))
    return concerned


def due_reminders(now=None) -> list[tuple[TermsVersion, list[int]]]:
    """Versions whose reminder is due (7 days before they apply), marked sent, with the agreements to remind."""
    now = now or timezone.now()
    found = []
    for version in TermsVersion.objects.notifying().filter(reminded_at__isnull=True, effective_at__gt=now):
        if version.reminder_due_at > now:
            continue
        with transaction.atomic():
            locked = TermsVersion.objects.select_for_update().get(pk=version.pk)
            if locked.reminded_at is not None:
                continue
            locked.reminded_at = now
            locked.save(update_fields=['reminded_at', 'updated_at'])
            found.append((locked, [agreement.pk for agreement in eligible(locked)]))
    return found


def accept_tacitly(now=None) -> list[TermsDecision]:
    """For every version in force that partners were told about, a tacit acceptance for each partner that hasn't decided on it."""
    now = now or timezone.now()
    made = []
    for version in TermsVersion.objects.notifying().filter(effective_at__lte=now).order_by('published_at'):
        for agreement_id in list(eligible(version).values_list('pk', flat=True)):
            with transaction.atomic():
                agreement = Agreement.objects.select_for_update().get(pk=agreement_id)
                if not eligible(version).filter(pk=agreement.pk).exists():
                    continue  # decided meanwhile
                made.append(_decide(agreement, version, TermsDecisionKind.ACCEPT, TermsDecisionMethod.TACIT, None))
    return made
