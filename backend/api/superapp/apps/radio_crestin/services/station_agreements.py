"""Station agreements: creating the requests, what the station's page shows, and recording its answers.

The page is www.radiocrestin.ro/acord-statie/<code>/; it reads and writes through
/api/v1/station-agreements/<code>/ (views/station_agreements_api.py).
"""
import unicodedata
from dataclasses import dataclass, field

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator, validate_email
from django.db import IntegrityError, transaction
from django.utils import timezone

from ..models import (
    AgreementStatus, ContactKind, ContactMessage, Decision, OwnerType, Platform, StationAgreement,
    StationAgreementSubmission, Stations,
)
from . import station_agreement_terms as terms, station_platforms
from .contact_form import clean_text

DEFAULT_COUNTRY = 'România'
DIRECT_STREAM_TYPE = 'direct_stream'

# name: (max length, kind). Kinds: text, multiline, email, url, owner_type.
FIELDS = {
    'station_name': (200, 'text'),
    'station_website': (300, 'url'),
    'station_email': (254, 'email'),
    'stream_urls': (2000, 'multiline'),
    'owner_type': (16, 'owner_type'),
    'legal_name': (200, 'text'),
    'tax_id': (40, 'text'),
    'registration_number': (80, 'text'),
    'address': (300, 'text'),
    'country': (100, 'text'),
    'music_licences': (1000, 'multiline'),
    'representative_name': (100, 'text'),
    'representative_role': (100, 'text'),
    'representative_email': (254, 'email'),
    'representative_phone': (40, 'text'),
    'signature': (100, 'text'),
    'notes': (2000, 'multiline'),
    'decline_reason': (2000, 'multiline'),
}
ACCEPT_REQUIRED = (
    'station_name', 'owner_type', 'legal_name', 'address', 'country',
    'representative_name', 'representative_email', 'signature',
)
# Required unless the station belongs to an individual.
ENTITY_REQUIRED = ('tax_id', 'representative_role')
DECLINE_REQUIRED = ('representative_name', 'representative_email')
DECLINE_FIELDS = ('station_name', 'representative_name', 'representative_role', 'representative_email',
                  'representative_phone', 'decline_reason')

_url_validator = URLValidator(schemes=['http', 'https'])


# Creating requests ---------------------------------------------------------------------------------------

def for_station(station: Stations) -> StationAgreement:
    """The station's agreement, created (addressed to the station's email) the first time."""
    existing = StationAgreement.objects.filter(station=station).first()
    if existing:
        return existing
    try:
        with transaction.atomic():
            return StationAgreement.objects.create(
                station=station, station_title=station.title, send_to=_first_email(station.email),
            )
    except IntegrityError:  # created meanwhile
        return StationAgreement.objects.get(station=station)


def create_missing() -> int:
    """An agreement for every public, enabled station that has none; returns how many were created."""
    stations = Stations.objects.filter(disabled=False, is_public=True, agreement__isnull=True)
    return sum(1 for station in stations if for_station(station))


def regenerate_code(agreement: StationAgreement) -> str:
    """A new secret link; the old one stops working at once."""
    for _attempt in range(5):
        try:
            with transaction.atomic():
                agreement.code = StationAgreement._meta.get_field('code').default()
                agreement.save(update_fields=['code', 'updated_at'])
                return agreement.code
        except IntegrityError:
            continue
    raise RuntimeError('Could not find a free code')


def _first_email(text: str) -> str:
    for candidate in (text or '').replace(';', ',').replace(' ', ',').split(','):
        candidate = candidate.strip()
        if candidate and _is_email(candidate):
            return candidate.lower()
    return ''


def _is_email(value: str) -> bool:
    try:
        validate_email(value)
    except ValidationError:
        return False
    return True


# What the page shows --------------------------------------------------------------------------------------

def prefill(agreement: StationAgreement) -> dict:
    """The form's starting values: the station's last answer, else what we know about the station."""
    last = agreement.latest_submission
    if last is not None:
        # Every answer is signed again, and a reason belongs to the answer it came with.
        fresh = ('signature', 'decline_reason')
        return {name: '' if name in fresh else getattr(last, name) for name in FIELDS}

    station = agreement.station
    values = {name: '' for name in FIELDS}
    values['country'] = DEFAULT_COUNTRY
    values['representative_email'] = agreement.send_to
    if station is not None:
        values.update(
            station_name=station.title,
            station_website=station.website or '',
            station_email=_first_email(station.email),
            stream_urls='\n'.join(_stream_urls(station)),
        )
        _prefill_from_contact_message(station, values)
    else:
        values['station_name'] = agreement.station_title
    return values


def _stream_urls(station: Stations) -> list[str]:
    """The station's own stream addresses (not our HLS copies), in order, without repeats."""
    urls = [station.stream_url] + list(
        station.station_streams.filter(type=DIRECT_STREAM_TYPE, enabled=True).values_list('stream_url', flat=True)
    )
    return list(dict.fromkeys(url.strip() for url in urls if url and url.strip()))


def _prefill_from_contact_message(station: Stations, values: dict):
    """Whoever proposed the station through the contact form is likely its representative."""
    message = (ContactMessage.objects.filter(kind=ContactKind.STATION, created_station=station)
               .order_by('-created_at').first())
    if message is None:
        return
    values['representative_name'] = message.name
    values['representative_phone'] = message.phone
    values['representative_email'] = values['representative_email'] or message.email


def page_data(agreement: StationAgreement) -> dict:
    """What GET /api/v1/station-agreements/<code>/ returns."""
    station = agreement.station
    last = agreement.latest_submission
    return {
        'status': agreement.status,
        'station': {
            'title': station.title if station else agreement.station_title,
            'slug': station.slug if station else '',
            'thumbnail_url': (station.thumbnail_url or '') if station else '',
            'website': (station.website or '') if station else '',
        },
        'values': prefill(agreement),
        'answer': {
            'decision': last.decision,
            'at': last.created_at.isoformat(),
            'terms_version': last.terms_version,
        } if last else None,
        # Every platform, in order; ticked: what the station allowed last time, else all of them.
        'platforms': {
            'options': list(Platform.values),
            'selected': list(last.platforms) if last and last.decision == Decision.ACCEPT else list(Platform.values),
        },
        'consents': terms.public_consents(),
        'terms': {
            'version': terms.TERMS_VERSION,
            'url': terms.terms_url(),
            'privacy_url': terms.privacy_url(),
            'operator': terms.OPERATOR_NAME,
            'contact_email': terms.CONTACT_EMAIL,
        },
    }


def mark_opened(agreement: StationAgreement):
    now = timezone.now()
    updates = {'last_opened_at': now}
    if agreement.first_opened_at is None:
        updates['first_opened_at'] = now
    if agreement.status in (AgreementStatus.NOT_SENT, AgreementStatus.SENT):
        updates['status'] = AgreementStatus.OPENED
    StationAgreement.objects.filter(pk=agreement.pk).update(**updates)
    for name, value in updates.items():
        setattr(agreement, name, value)


# Answers --------------------------------------------------------------------------------------------------

@dataclass
class Answer:
    decision: str = ''
    values: dict = field(default_factory=dict)
    platforms: list = field(default_factory=list)
    consents: list = field(default_factory=list)
    errors: dict = field(default_factory=dict)


def validate(post) -> Answer:
    """The page's answer (form fields, `consents` repeated per ticked key), with {field: code} errors."""
    answer = Answer(decision=post.get('decision', ''))
    if answer.decision not in Decision.values:
        answer.errors['decision'] = 'invalid_choice'
        return answer

    for name, (max_length, kind) in FIELDS.items():
        value = clean_text(post.get(name, ''))
        if kind != 'multiline':
            value = ' '.join(value.split())
        if len(value) > max_length:
            answer.errors[name] = 'too_long'
        elif value:
            error = _check(kind, value)
            if error:
                answer.errors[name] = error
        if kind == 'email':
            value = value.lower()
        if kind == 'url' and value and '://' not in value:
            value = f'https://{value}'
        answer.values[name] = value

    if answer.decision == Decision.ACCEPT:
        _check_accept(post, answer)
    else:
        answer.values = {name: answer.values[name] if name in DECLINE_FIELDS else '' for name in FIELDS}
        _require(answer, DECLINE_REQUIRED)
    return answer


def _check(kind: str, value: str):
    if kind == 'email' and not _is_email(value):
        return 'invalid_email'
    if kind == 'url':
        try:
            _url_validator(value if '://' in value else f'https://{value}')
        except ValidationError:
            return 'invalid_url'
    if kind == 'owner_type' and value not in OwnerType.values:
        return 'invalid_choice'
    return None


def _getlist(post, name: str) -> set:
    return set(post.getlist(name)) if hasattr(post, 'getlist') else set(post.get(name, []))


def _check_accept(post, answer: Answer):
    required = list(ACCEPT_REQUIRED)
    if answer.values['owner_type'] != OwnerType.INDIVIDUAL:
        required += ENTITY_REQUIRED
    _require(answer, required)
    answer.values['decline_reason'] = ''

    signature = answer.values['signature']
    if signature and 'signature' not in answer.errors and \
            _normalized_name(signature) != _normalized_name(answer.values['representative_name']):
        answer.errors['signature'] = 'signature_mismatch'

    chosen = _getlist(post, 'platforms')
    answer.platforms = [key for key in Platform.values if key in chosen]
    if not answer.platforms:
        answer.errors['platforms'] = 'required'

    ticked = _getlist(post, 'consents')
    missing = [key for key in terms.CONSENT_KEYS if key not in ticked]
    if missing:
        answer.errors['consents'] = 'required'
        answer.errors.update({f'consent_{key}': 'required' for key in missing})
    answer.consents = [{'key': key, 'text': terms.consent_text(key)} for key in terms.CONSENT_KEYS if key in ticked]


def _require(answer: Answer, names):
    for name in names:
        if not answer.values.get(name) and name not in answer.errors:
            answer.errors[name] = 'required'


def _normalized_name(text: str) -> str:
    """Compares names without case, diacritics or punctuation: "Ion  Popescu-Ionescu" = "ion popescu ionescu"."""
    without_marks = ''.join(c for c in unicodedata.normalize('NFKD', text) if not unicodedata.combining(c))
    words = ''.join(c if c.isalnum() else ' ' for c in without_marks.casefold()).split()
    return ' '.join(words)


def record(agreement: StationAgreement, answer: Answer, *, ip=None, country_code='', user_agent='') -> StationAgreementSubmission:
    """Stores the answer as a new, unchanged submission and moves the agreement to Accepted or Declined."""
    with transaction.atomic():
        submission = StationAgreementSubmission.objects.create(
            agreement=agreement,
            decision=answer.decision,
            platforms=answer.platforms,
            consents=answer.consents,
            terms_version=terms.TERMS_VERSION if answer.decision == Decision.ACCEPT else '',
            ip=ip,
            country_code=(country_code or '')[:2],
            user_agent=(user_agent or '')[:300],
            **answer.values,
        )
        agreement.latest_submission = submission
        agreement.answered_at = submission.created_at
        agreement.status = AgreementStatus.ACCEPTED if answer.decision == Decision.ACCEPT else AgreementStatus.DECLINED
        if agreement.station_id and agreement.station.title != agreement.station_title:
            agreement.station_title = agreement.station.title
        agreement.save(update_fields=['latest_submission', 'answered_at', 'status', 'station_title', 'updated_at'])
        if agreement.station_id:
            # The answer decides where the station shows, at once (a decline: nowhere).
            station_platforms.refresh(agreement.station)
    return submission


# Sending --------------------------------------------------------------------------------------------------

def mark_sent(agreement: StationAgreement):
    """Counts a request email; an agreement nobody answered yet moves to Sent."""
    agreement.sent_count += 1
    agreement.last_sent_at = timezone.now()
    fields = ['sent_count', 'last_sent_at', 'updated_at']
    if agreement.status == AgreementStatus.NOT_SENT:
        agreement.status = AgreementStatus.SENT
        fields.append('status')
    agreement.save(update_fields=fields)
