"""Sends the agreements' emails (services/agreement_emails) off the request."""
import logging

from celery import shared_task

from ..models import Agreement, AgreementAnswer
from ..services import agreement_emails

logger = logging.getLogger(__name__)


# Resend accepts a few emails a second; a bulk send of every station goes out at this pace.
@shared_task(rate_limit='30/m')
def send_agreement_request(agreement_id: int):
    agreement = Agreement.objects.select_related('station').filter(pk=agreement_id).first()
    if agreement is None:
        return {'success': False, 'message': 'not found'}
    try:
        sent = agreement_emails.send_request(agreement)
    except Exception as error:
        logger.error('Agreement request %s failed: %s', agreement_id, error)
        return {'success': False, 'message': str(error)}
    return {'success': sent, 'message': '' if sent else 'no address'}


@shared_task(rate_limit='30/m')
def send_agreement_requests_together(agreement_ids: list[int], to: str):
    """One email to `to` with the links of several stations (one owner's)."""
    chosen = list(Agreement.objects.select_related('station').filter(pk__in=agreement_ids).order_by('title'))
    if not chosen:
        return {'success': False, 'message': 'not found'}
    try:
        agreement_emails.send_joint_request(chosen, to)
    except Exception as error:
        logger.error('Joint agreement request %s failed: %s', agreement_ids, error)
        return {'success': False, 'message': str(error)}
    return {'success': True, 'message': ''}


@shared_task
def send_agreement_answer_emails(answer_id: int):
    answer = AgreementAnswer.objects.select_related('agreement__station').filter(pk=answer_id).first()
    if answer is None:
        return {'success': False, 'message': 'not found'}
    return {'success': True, 'sent': agreement_emails.send_answer_emails(answer)}
