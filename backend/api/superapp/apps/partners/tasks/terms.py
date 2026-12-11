"""The terms' emails off the request, and the daily schedule: the reminder 7 days before a new version applies, then
its tacit acceptance (services/terms.py). Resend accepts a few emails a second: a version's emails go out at
30 a minute, like the agreements' requests."""
import logging

from celery import shared_task

from superapp.apps.radio_crestin.models import Agreement

from ..models import TermsDecision, TermsVersion
from ..services import emails, terms

logger = logging.getLogger(__name__)

PUBLISHED, REMINDER, TACIT = 'published', 'reminder', 'tacit'


@shared_task(rate_limit='30/m', soft_time_limit=60, time_limit=60)
def send_terms_email(kind: str, version_id: int = 0, agreement_id: int = 0, decision_id: int = 0):
    """One partner's email about a version: published, reminder (both still undecided only), or tacit."""
    try:
        if kind == TACIT:
            decision = TermsDecision.objects.select_related('agreement__owner', 'terms_version').filter(
                pk=decision_id).first()
            message = emails.terms_tacit(decision) if decision else None
        else:
            version = TermsVersion.objects.filter(pk=version_id).first()
            agreement = Agreement.objects.select_related('owner').filter(pk=agreement_id).first()
            if version is None or agreement is None or not terms.eligible(version).filter(pk=agreement.pk).exists():
                return {'success': False, 'message': 'not concerned'}
            build = emails.terms_published if kind == PUBLISHED else emails.terms_reminder
            message = build(version, agreement)
        if message is None:
            return {'success': False, 'message': 'not found'}
        return {'success': emails.send(message)}
    except Exception as error:
        logger.error('Terms email %s (version %s, agreement %s, decision %s) failed: %s',
                     kind, version_id, agreement_id, decision_id, error)
        return {'success': False, 'message': str(error)}


@shared_task(soft_time_limit=60, time_limit=60)
def send_leaving_emails(decision_id: int, email: str, station_titles: list):
    """The partner's confirmation and the team's notice; one failing doesn't stop the other."""
    decision = TermsDecision.objects.select_related('agreement__owner', 'terms_version').filter(pk=decision_id).first()
    if decision is None:
        return {'success': False, 'message': 'not found'}
    sent = {}
    builds = {'partner': lambda: emails.account_deleted(decision.agreement, decision.terms_version, email,
                                                        station_titles),
              'team': lambda: emails.team_account_deleted(decision.agreement, decision.terms_version, email,
                                                          station_titles)}
    for who, build in builds.items():
        try:
            sent[who] = emails.send(build())
        except Exception as error:
            logger.error('Account deleted email (%s) for decision %s failed: %s', who, decision_id, error)
            sent[who] = False
    return {'success': True, 'sent': sent}


def queue_published(version: TermsVersion, agreement_ids: list[int]):
    for agreement_id in agreement_ids:
        send_terms_email.delay(PUBLISHED, version_id=version.pk, agreement_id=agreement_id)


@shared_task(soft_time_limit=300, time_limit=300)
def run_terms_schedule():
    """Daily: the reminders due, then the tacit acceptances due, each with its email."""
    reminders = 0
    for version, agreement_ids in terms.due_reminders():
        for agreement_id in agreement_ids:
            send_terms_email.delay(REMINDER, version_id=version.pk, agreement_id=agreement_id)
        reminders += len(agreement_ids)
    accepted = terms.accept_tacitly()
    for decision in accepted:
        send_terms_email.delay(TACIT, decision_id=decision.pk)
    return {'reminders': reminders, 'tacit': len(accepted)}
