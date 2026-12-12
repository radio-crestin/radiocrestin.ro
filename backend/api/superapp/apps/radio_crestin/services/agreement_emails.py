"""The agreements' emails: the request (and reminders), the signer's copy, the team's notice.

Plain text, written as a personal note from the sender. A station owner's request also has an HTML part, so its
link can show the primary station's short address on the site (`update_link`). Replies go to
CONTACT_EMAIL. Mail goes out through Resend when RESEND_API_KEY is set (authentication/settings.py).
"""
import logging
import os
from dataclasses import dataclass
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.core.exceptions import ObjectDoesNotExist
from django.core.mail import EmailMessage, EmailMultiAlternatives
from django.template.loader import render_to_string
from django.urls import reverse

from ..models import LEGACY_COMPANY, Agreement, AgreementAnswer, AgreementKind, Decision, OwnerType
from . import agreement_terms as terms, agreements, contact_notify

logger = logging.getLogger(__name__)

TEMPLATES = 'radio_crestin/agreements/'
ROMANIA = ZoneInfo('Europe/Bucharest')
SENDER_NAME = 'Iosif Nicolae'
STATION_SUBJECT = 'Actualizare stații radio'  # the user's words, for every owner
# The site forwards <this>/<code>/ to the admin's access page (web/src/common/utils/partnerPortal.ts).
UPDATE_PATH = '/{slug}/actualizare-date'
SIGNER_COPIES_PER_DAY = 5

# Labels of the signer's copy, in the form's order.
FIELD_LABELS = (
    ('name', 'Nume'),
    ('website', 'Site'),
    ('public_email', 'E-mail public'),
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
    ('representative_email', 'E-mail'),
    ('representative_phone', 'Telefon'),
    ('notes', 'Observații'),
    ('decline_reason', 'Motivul'),
)
OWNER_CONTACT_LABELS = (
    ('public_email', 'E-mail public (pentru toate stațiile)'),
    ('phone', 'Telefon public (pentru toate stațiile)'),
    ('whatsapp', 'WhatsApp (pentru toate stațiile)'),
)
STATION_LABELS = (
    ('name', 'Nume'),
    ('website', 'Site'),
    ('facebook', 'Pagina de Facebook'),
    ('stream_url', 'Adresa fluxului live'),
    ('public_email', 'E-mail public al stației'),
    ('phone', 'Telefon public al stației'),
    ('whatsapp', 'WhatsApp al stației'),
)
NEW_STATION_LABELS = (
    ('website', 'Site'),
    ('listen_url', 'Unde se ascultă'),
    ('description', 'Descriere'),
    ('denomination', 'Confesiune'),
    ('denomination_other', 'Confesiune (alta)'),
    ('mission', 'Misiune'),
    ('station_email', 'E-mail'),
    ('facebook_url', 'Facebook'),
    ('note', 'Observații'),
)
NEW_LOGO = 'trimisă. O verificăm înainte de a o afișa în aplicații'
OWNER_LABELS = {
    OwnerType.ORGANIZATION: 'Organizație',
    LEGACY_COMPANY: 'Organizație',  # an answer signed before owners were organizations or individuals
    OwnerType.INDIVIDUAL: 'Persoană fizică',
}


def _one_line(text: str) -> str:
    return ' '.join(str(text).split())


def _title(agreement: Agreement) -> str:
    return agreement.owner.name if agreement.owner_id else agreement.title


def _text(name: str, context: dict) -> str:
    return render_to_string(f'{TEMPLATES}{name}.txt', {**context, 'sender_name': SENDER_NAME})


# The request ----------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class UpdateLink:
    text: str
    url: str


def update_link(agreement: Agreement, stations: list) -> UpdateLink:
    """The station request's link: the primary station's address on the site, shown, and behind it the same with the
    code, the only way in (without it, the site opens the admin's sign-in). An owner without stations: the code's
    access page itself."""
    if not stations:
        return UpdateLink(terms.page_url(agreement), terms.page_url(agreement))
    shown = terms.site_url() + UPDATE_PATH.format(slug=stations[0].slug)
    return UpdateLink(shown, f'{shown}/{agreement.code}/')


def request_email(agreement: Agreement, to: str = '') -> EmailMessage:
    """The link to its page; an owner's lists all its stations, which the one page covers."""
    if agreement.kind == AgreementKind.STATION:
        return _station_request(agreement, to)
    reminder = agreement.sent_count > 0
    title = _title(agreement)
    context = {'page_url': terms.page_url(agreement), 'reminder': reminder, 'title': title}
    return EmailMessage(
        subject=_subject(f'Actualizare date {title}', reminder),
        body=_text(f'request_email_{agreement.kind}', context), to=[to or agreements.recipient(agreement)],
        reply_to=[terms.CONTACT_EMAIL],
    )


def _station_request(agreement: Agreement, to: str) -> EmailMultiAlternatives:
    reminder = agreement.sent_count > 0
    stations = agreements.stations_of(agreement)
    context = {'reminder': reminder, 'link': update_link(agreement, stations),
               'stations': [station.title for station in stations] or [_title(agreement)]}
    email = EmailMultiAlternatives(
        subject=_subject(STATION_SUBJECT, reminder), body=_text('request_email_station', context),
        to=[to or agreements.recipient(agreement)], reply_to=[terms.CONTACT_EMAIL],
    )
    email.attach_alternative(render_to_string(f'{TEMPLATES}request_email_station.html', context), 'text/html')
    return email


def _subject(text: str, reminder: bool) -> str:
    return _one_line(('Reamintire: ' if reminder else '') + text)[:180]


def send_request(agreement: Agreement) -> bool:
    """Emails the party its link and counts it as sent; False when it has no address to send to."""
    if not agreements.recipient(agreement):
        return False
    request_email(agreement).send(fail_silently=False)
    agreements.mark_sent(agreement)
    return True


# After an answer ------------------------------------------------------------------------------------------

def answer_rows(answer: AgreementAnswer) -> list[tuple[str, str]]:
    """The answer's own fields (a producer's details, an owner's and its representative's), with the owner's
    public contacts."""
    rows = []
    for name, label in FIELD_LABELS:
        value = getattr(answer, name)
        if name == 'owner_type':
            value = OWNER_LABELS.get(value, value)
        if value:
            rows.append((label, value))
    for name, label in OWNER_CONTACT_LABELS:
        value = (answer.owner_contacts or {}).get(name)
        if value:
            rows.append((label, value))
    if answer.artwork:
        rows.append(('Imagine nouă', NEW_LOGO))
    return rows


def station_sections(answer: AgreementAnswer) -> list[tuple[str, list[tuple[str, str]]]]:
    """Each station's details in the answer, then each station it asks us to add: [(heading, rows)]."""
    sections = []
    for row in answer.stations.all():
        if row.remove:
            sections.append((row.name or str(row.station or ''), [('Cerere', 'Eliminarea stației din Radio Creștin')]))
            continue
        rows = [(label, getattr(row, name)) for name, label in STATION_LABELS if getattr(row, name)]
        if row.artwork:
            rows.append(('Siglă nouă', NEW_LOGO))
        sections.append((row.name or str(row.station or ''), rows))
    for added in answer.new_stations or []:
        rows = [(label, added[name]) for name, label in NEW_STATION_LABELS if added.get(name)]
        sections.append((f"Stație nouă: {added.get('station_name', '')}", rows))
    return sections


def _answer_context(answer: AgreementAnswer) -> dict:
    agreement = answer.agreement
    return {
        'answer': answer,
        'is_station': agreement.kind == AgreementKind.STATION,
        'accepted': answer.decision == Decision.ACCEPT,
        'title': answer.name or _title(agreement),
        'rows': answer_rows(answer),
        'sections': station_sections(answer),
        'station_count': len(agreements.stations_of(agreement)),
        'consents': [item['text'] for item in answer.consents],
        'answered_at': answer.created_at.astimezone(ROMANIA).strftime('%d.%m.%Y, ora %H:%M (ora României)'),
        'page_url': terms.page_url(agreement),
        'terms_url': terms.terms_url(agreement),
        'contact_email': terms.CONTACT_EMAIL,
    }


def signer_address(answer: AgreementAnswer) -> str:
    """Where the signer's copy goes: the partner's login (the partner pages ask no representative's email), else the
    email the old update page asked for."""
    try:
        user = answer.agreement.partner_account.user
    except ObjectDoesNotExist:
        user = None
    login = user.email if user is not None and user.has_usable_password() else ''  # an invited login: not yet
    return login or answer.representative_email


def confirmation_email(answer: AgreementAnswer) -> EmailMessage:
    """The signer's copy of what they sent, with the link to change it."""
    context = _answer_context(answer)
    what = 'datele' if context['accepted'] else 'cererea'
    signer = signer_address(answer)
    # The party's own address sees every answer given in its name, whoever filled in the form.
    known_address = agreements.recipient(answer.agreement)
    cc = [known_address] if known_address and known_address != signer else []
    return EmailMessage(
        subject=_one_line(f"Am primit {what} pentru {context['title']}")[:180],
        body=_text('confirmation_email', context), to=[signer], cc=cc,
        reply_to=[terms.CONTACT_EMAIL],
    )


def team_email(answer: AgreementAnswer) -> EmailMessage:
    context = _answer_context(answer)
    decision = 'ACCEPTAT' if context['accepted'] else 'REFUZAT'
    kind = answer.agreement.get_kind_display()
    signer = signer_address(answer)
    lines = [f'{kind} {context["title"]}: {decision} de {answer.representative_name}'
             + (f' <{signer}>' if signer else ''), '']
    lines += [f'{label}: {value}' for label, value in context['rows']]
    for heading, rows in context['sections']:
        lines += ['', heading] + [f'{label}: {value}' for label, value in rows]
    if answer.new_stations:
        lines += ['', 'Găsiți cererile de adăugare a stațiilor în „Mesaje”, la „Stație nouă”.']
    if answer.agreement.to_review:
        lines += ['', 'Pentru a verifica modificările, deschideți acordul și apăsați „Verifică modificările”.']
    lines += ['', f'Deschideți acordul în panoul de administrare: {admin_url(answer.agreement)}']
    return EmailMessage(
        subject=_one_line(f'[Radio Creștin] Acord {context["title"]}: {decision}')[:180],
        body='\n'.join(lines), to=contact_notify.recipients(), reply_to=[signer] if signer else None,
    )


def admin_url(agreement: Agreement) -> str:
    base = os.environ.get(contact_notify.ADMIN_BASE_URL_ENV, contact_notify.DEFAULT_ADMIN_BASE_URL).rstrip('/')
    return base + reverse('admin:radio_crestin_agreement_change', args=(agreement.pk,))


def _signer_copies_left(answer: AgreementAnswer) -> bool:
    """Anyone with the link picks where the copy goes: at most a few a day per agreement, so it can't spam."""
    since = answer.created_at - timedelta(days=1)
    return answer.agreement.answers.filter(created_at__gt=since).count() <= SIGNER_COPIES_PER_DAY


def send_answer_emails(answer: AgreementAnswer, signer: bool = True) -> dict:
    """The signer's copy (unless `signer` is False: the partner portal's small edits) and the team's notice:
    {who: sent?}; one failing doesn't stop the other."""
    emails = {}
    if signer and signer_address(answer) and _signer_copies_left(answer):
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
