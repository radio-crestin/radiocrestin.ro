"""The station agreement's emails: the request (and reminders), the signer's copy, the team's notice.

Replies go to CONTACT_EMAIL. Mail goes out through Resend when RESEND_API_KEY is set (authentication/settings.py).
"""
import logging
import os
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.core.mail import EmailMessage, EmailMultiAlternatives
from django.template.loader import render_to_string
from django.urls import reverse

from ..models import Decision, OwnerType, StationAgreement, StationAgreementSubmission
from . import contact_notify, station_agreement_terms as terms
from . import station_agreements

logger = logging.getLogger(__name__)

TEMPLATES = 'radio_crestin/station_agreements/'
ROMANIA = ZoneInfo('Europe/Bucharest')
SIGNER_COPIES_PER_DAY = 5

# Labels of the signer's copy, in the form's order.
FIELD_LABELS = (
    ('station_name', 'Numele stației'),
    ('station_website', 'Site'),
    ('station_email', 'Email public'),
    ('stream_urls', 'Adresele fluxului'),
    ('owner_type', 'Titular'),
    ('legal_name', 'Denumire / nume'),
    ('tax_id', 'CUI / CIF'),
    ('registration_number', 'Nr. de înregistrare'),
    ('address', 'Adresă'),
    ('country', 'Țara'),
    ('music_licences', 'Licențe muzică'),
    ('representative_name', 'Reprezentant'),
    ('representative_role', 'Calitatea'),
    ('representative_email', 'Email'),
    ('representative_phone', 'Telefon'),
    ('notes', 'Observații'),
    ('decline_reason', 'Motivul'),
)
OWNER_LABELS = {
    OwnerType.COMPANY: 'Firmă',
    OwnerType.ORGANIZATION: 'Asociație, fundație sau biserică',
    OwnerType.INDIVIDUAL: 'Persoană fizică',
}


def _one_line(text: str) -> str:
    return ' '.join(str(text).split())


def _station_title(agreement: StationAgreement) -> str:
    return agreement.station.title if agreement.station_id else agreement.station_title


def _rendered(name: str, context: dict) -> tuple[str, str]:
    return render_to_string(f'{TEMPLATES}{name}.txt', context), render_to_string(f'{TEMPLATES}{name}.html', context)


# The request ----------------------------------------------------------------------------------------------

def request_email(agreement: StationAgreement) -> EmailMultiAlternatives:
    title = _station_title(agreement)
    reminder = agreement.sent_count > 0
    context = {
        'station_title': title,
        'page_url': terms.page_url(agreement.code),
        'terms_url': terms.terms_url(),
        'site_url': terms.site_url(),
        'reminder': reminder,
    }
    text, html = _rendered('request_email', context)
    subject = ('Reamintire: ' if reminder else '') + f'Actualizați datele stației {title} în Radio Creștin'
    email = EmailMultiAlternatives(
        subject=_one_line(subject)[:180], body=text, to=[agreement.send_to], reply_to=[terms.CONTACT_EMAIL],
    )
    email.attach_alternative(html, 'text/html')
    return email


def send_request(agreement: StationAgreement) -> bool:
    """Emails the station its link; False when it has no address to send to."""
    if not agreement.send_to:
        return False
    request_email(agreement).send(fail_silently=False)
    station_agreements.mark_sent(agreement)
    return True


# After an answer ------------------------------------------------------------------------------------------

def answer_rows(submission: StationAgreementSubmission) -> list[tuple[str, str]]:
    rows = []
    for name, label in FIELD_LABELS:
        value = getattr(submission, name)
        if name == 'owner_type':
            value = OWNER_LABELS.get(value, value)
        if value:
            rows.append((label, value))
    if submission.platforms:
        names = ', '.join(terms.PLATFORM_LABELS_RO.get(key, key) for key in submission.platforms)
        rows.append(('Unde apare', names))
    return rows


def _answer_context(submission: StationAgreementSubmission) -> dict:
    agreement = submission.agreement
    return {
        'submission': submission,
        'accepted': submission.decision == Decision.ACCEPT,
        'station_title': submission.station_name or _station_title(agreement),
        'rows': answer_rows(submission),
        'consents': [item['text'] for item in submission.consents],
        'answered_at': submission.created_at.astimezone(ROMANIA).strftime('%d.%m.%Y, ora %H:%M (ora României)'),
        'page_url': terms.page_url(agreement.code),
        'terms_url': terms.terms_url(),
        'operator': terms.OPERATOR_NAME,
        'contact_email': terms.CONTACT_EMAIL,
    }


def confirmation_email(submission: StationAgreementSubmission) -> EmailMultiAlternatives:
    """The signer's copy of what they sent, with the link to change it."""
    context = _answer_context(submission)
    text, html = _rendered('confirmation_email', context)
    what = 'datele' if context['accepted'] else 'cererea'
    # The station's own address sees every answer given in its name, whoever filled in the form.
    station_address = submission.agreement.send_to
    cc = [station_address] if station_address and station_address != submission.representative_email else []
    email = EmailMultiAlternatives(
        subject=_one_line(f"Am primit {what} pentru {context['station_title']}")[:180],
        body=text, to=[submission.representative_email], cc=cc, reply_to=[terms.CONTACT_EMAIL],
    )
    email.attach_alternative(html, 'text/html')
    return email


def team_email(submission: StationAgreementSubmission) -> EmailMessage:
    context = _answer_context(submission)
    decision = 'ACCEPTAT' if context['accepted'] else 'REFUZAT'
    lines = [f'{context["station_title"]}: {decision} de {submission.representative_name} '
             f'<{submission.representative_email}>', '']
    lines += [f'{label}: {value}' for label, value in context['rows']]
    lines += ['', f'Deschide în admin: {admin_url(submission.agreement)}']
    return EmailMessage(
        subject=_one_line(f'[Radio Crestin] Acord stație: {context["station_title"]}: {decision}')[:180],
        body='\n'.join(lines), to=contact_notify.recipients(), reply_to=[submission.representative_email],
    )


def admin_url(agreement: StationAgreement) -> str:
    base = os.environ.get(contact_notify.ADMIN_BASE_URL_ENV, contact_notify.DEFAULT_ADMIN_BASE_URL).rstrip('/')
    return base + reverse('admin:radio_crestin_stationagreement_change', args=(agreement.pk,))


def _signer_copies_left(submission: StationAgreementSubmission) -> bool:
    """Anyone with the link picks where the copy goes: at most a few a day per station, so it can't spam."""
    since = submission.created_at - timedelta(days=1)
    return submission.agreement.submissions.filter(created_at__gt=since).count() <= SIGNER_COPIES_PER_DAY


def send_answer_emails(submission: StationAgreementSubmission) -> dict:
    """The signer's copy and the team's notice: {who: sent?}; one failing doesn't stop the other."""
    emails = {}
    if submission.representative_email and _signer_copies_left(submission):
        emails['signer'] = confirmation_email
    if contact_notify.recipients():
        emails['team'] = team_email
    sent = {}
    for who, build in emails.items():
        try:
            build(submission).send(fail_silently=False)
            sent[who] = True
        except Exception as error:
            logger.error('Station agreement %s email for answer %s failed: %s', who, submission.pk, error)
            sent[who] = False
    return sent
