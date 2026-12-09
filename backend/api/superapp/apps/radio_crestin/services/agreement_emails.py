"""The agreements' emails: the request (and reminders), the signer's copy, the team's notice.

Plain text, written as a personal note from the sender: no HTML, just the link. Replies go to
CONTACT_EMAIL. Mail goes out through Resend when RESEND_API_KEY is set (authentication/settings.py).
"""
import logging
import os
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.core.mail import EmailMessage
from django.template.loader import render_to_string
from django.urls import reverse

from ..models import Agreement, AgreementAnswer, AgreementKind, Decision, OwnerType
from . import agreement_terms as terms, agreements, contact_notify

logger = logging.getLogger(__name__)

TEMPLATES = 'radio_crestin/agreements/'
ROMANIA = ZoneInfo('Europe/Bucharest')
SENDER_NAME = 'Iosif Nicolae'
SIGNER_COPIES_PER_DAY = 5

# Labels of the signer's copy, in the form's order.
FIELD_LABELS = (
    ('name', 'Nume'),
    ('website', 'Site'),
    ('public_email', 'Email public'),
    ('phone', 'Telefon public'),
    ('whatsapp', 'WhatsApp'),
    ('facebook', 'Pagina de Facebook'),
    ('stream_url', 'Adresa fluxului live'),
    ('catalogue', 'Melodiile'),
    ('owner_type', 'Titular'),
    ('legal_name', 'Denumire / nume'),
    ('tax_id', 'CUI / CIF'),
    ('registration_number', 'Nr. de înregistrare'),
    ('address', 'Adresă'),
    ('country', 'Țara'),
    ('rights_info', 'Drepturi și licențe'),
    ('representative_name', 'Reprezentant'),
    ('representative_role', 'Funcția'),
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


def _title(agreement: Agreement) -> str:
    return agreement.station.title if agreement.station_id else agreement.title


def _text(name: str, context: dict) -> str:
    return render_to_string(f'{TEMPLATES}{name}.txt', {**context, 'sender_name': SENDER_NAME})


# The request ----------------------------------------------------------------------------------------------

def request_email(agreement: Agreement, to: str = '') -> EmailMessage:
    title = _title(agreement)
    reminder = agreement.sent_count > 0
    context = {'title': title, 'page_url': terms.page_url(agreement), 'reminder': reminder}
    return EmailMessage(
        subject=_subject(f'Actualizare date {title}', reminder),
        body=_text(f'request_email_{agreement.kind}', context), to=[to or agreement.send_to],
        reply_to=[terms.CONTACT_EMAIL],
    )


def joint_request_email(chosen: list[Agreement], to: str) -> EmailMessage:
    """One email with several stations' links (stations with one owner), each to its own page."""
    if len(chosen) == 1:
        return request_email(chosen[0], to)
    titles = [_title(agreement) for agreement in chosen]
    reminder = all(agreement.sent_count > 0 for agreement in chosen)
    named = _and_list(titles) if len(titles) <= 3 else f'pentru {_stations(len(titles))}'
    context = {
        'stations': [{'title': title, 'page_url': terms.page_url(agreement)}
                     for title, agreement in zip(titles, chosen)],
        'reminder': reminder,
    }
    return EmailMessage(
        subject=_subject(f'Actualizare date {named}', reminder),
        body=_text('request_email_stations', context), to=[to], reply_to=[terms.CONTACT_EMAIL],
    )


def _subject(text: str, reminder: bool) -> str:
    return _one_line(('Reamintire: ' if reminder else '') + text)[:180]


def _and_list(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} și {names[-1]}"


def _stations(count: int) -> str:
    """"5 stații", "20 de stații": Romanian adds "de" when the last two digits are 00 or 20 and up."""
    return f'{count} de stații' if count % 100 == 0 or count % 100 >= 20 else f'{count} stații'


def send_request(agreement: Agreement) -> bool:
    """Emails the party its link; False when it has no address to send to."""
    if not agreement.send_to:
        return False
    request_email(agreement).send(fail_silently=False)
    agreements.mark_sent(agreement)
    return True


def send_joint_request(chosen: list[Agreement], to: str):
    """Emails several stations' links to one address; each counts as sent."""
    joint_request_email(chosen, to).send(fail_silently=False)
    for agreement in chosen:
        agreements.mark_sent(agreement)


# After an answer ------------------------------------------------------------------------------------------

def answer_rows(answer: AgreementAnswer) -> list[tuple[str, str]]:
    rows = []
    for name, label in FIELD_LABELS:
        value = getattr(answer, name)
        if name == 'owner_type':
            value = OWNER_LABELS.get(value, value)
        if value:
            rows.append((label, value))
    if answer.artwork:
        rows.append(('Imagine nouă', 'trimisă; o verificăm înainte s-o afișăm în aplicații'))
    return rows


def _answer_context(answer: AgreementAnswer) -> dict:
    agreement = answer.agreement
    return {
        'answer': answer,
        'is_station': agreement.kind == AgreementKind.STATION,
        'accepted': answer.decision == Decision.ACCEPT,
        'title': answer.name or _title(agreement),
        'rows': answer_rows(answer),
        'consents': [item['text'] for item in answer.consents],
        'answered_at': answer.created_at.astimezone(ROMANIA).strftime('%d.%m.%Y, ora %H:%M (ora României)'),
        'page_url': terms.page_url(agreement),
        'terms_url': terms.terms_url(agreement),
        'contact_email': terms.CONTACT_EMAIL,
    }


def confirmation_email(answer: AgreementAnswer) -> EmailMessage:
    """The signer's copy of what they sent, with the link to change it."""
    context = _answer_context(answer)
    what = 'datele' if context['accepted'] else 'cererea'
    # The party's own address sees every answer given in its name, whoever filled in the form.
    known_address = answer.agreement.send_to
    cc = [known_address] if known_address and known_address != answer.representative_email else []
    return EmailMessage(
        subject=_one_line(f"Am primit {what} pentru {context['title']}")[:180],
        body=_text('confirmation_email', context), to=[answer.representative_email], cc=cc,
        reply_to=[terms.CONTACT_EMAIL],
    )


def team_email(answer: AgreementAnswer) -> EmailMessage:
    context = _answer_context(answer)
    decision = 'ACCEPTAT' if context['accepted'] else 'REFUZAT'
    kind = answer.agreement.get_kind_display()
    lines = [f'{kind} {context["title"]}: {decision} de {answer.representative_name} '
             f'<{answer.representative_email}>', '']
    lines += [f'{label}: {value}' for label, value in context['rows']]
    if answer.agreement.to_review:
        lines += ['', 'Sunt modificări de verificat: deschideți acordul în admin și apăsați „Review changes”.']
    lines += ['', f'Deschide în admin: {admin_url(answer.agreement)}']
    return EmailMessage(
        subject=_one_line(f'[Radio Crestin] Acord {context["title"]}: {decision}')[:180],
        body='\n'.join(lines), to=contact_notify.recipients(), reply_to=[answer.representative_email],
    )


def admin_url(agreement: Agreement) -> str:
    base = os.environ.get(contact_notify.ADMIN_BASE_URL_ENV, contact_notify.DEFAULT_ADMIN_BASE_URL).rstrip('/')
    return base + reverse('admin:radio_crestin_agreement_change', args=(agreement.pk,))


def _signer_copies_left(answer: AgreementAnswer) -> bool:
    """Anyone with the link picks where the copy goes: at most a few a day per agreement, so it can't spam."""
    since = answer.created_at - timedelta(days=1)
    return answer.agreement.answers.filter(created_at__gt=since).count() <= SIGNER_COPIES_PER_DAY


def send_answer_emails(answer: AgreementAnswer) -> dict:
    """The signer's copy and the team's notice: {who: sent?}; one failing doesn't stop the other."""
    emails = {}
    if answer.representative_email and _signer_copies_left(answer):
        emails['signer'] = confirmation_email
    if contact_notify.recipients():
        emails['team'] = team_email
    sent = {}
    for who, build in emails.items():
        try:
            build(answer).send(fail_silently=False)
            sent[who] = True
        except Exception as error:
            logger.error('Agreement %s email for answer %s failed: %s', who, answer.pk, error)
            sent[who] = False
    return sent
