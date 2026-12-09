"""Sends the station agreement emails (services/station_agreement_emails) off the request."""
import logging

from celery import shared_task

from ..models import StationAgreement, StationAgreementSubmission
from ..services import station_agreement_emails

logger = logging.getLogger(__name__)


# Resend accepts a few emails a second; a bulk send of every station goes out at this pace.
@shared_task(rate_limit='30/m')
def send_station_agreement_request(agreement_id: int):
    agreement = StationAgreement.objects.select_related('station').filter(pk=agreement_id).first()
    if agreement is None:
        return {'success': False, 'message': 'not found'}
    try:
        sent = station_agreement_emails.send_request(agreement)
    except Exception as error:
        logger.error('Station agreement request %s failed: %s', agreement_id, error)
        return {'success': False, 'message': str(error)}
    return {'success': sent, 'message': '' if sent else 'no address'}


@shared_task
def send_station_agreement_answer_emails(submission_id: int):
    submission = (StationAgreementSubmission.objects.select_related('agreement__station')
                  .filter(pk=submission_id).first())
    if submission is None:
        return {'success': False, 'message': 'not found'}
    return {'success': True, 'sent': station_agreement_emails.send_answer_emails(submission)}
