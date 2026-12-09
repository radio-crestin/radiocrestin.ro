"""Agreements: creating the requests, what the party's page shows, and recording its answers.

The pages are www.radiocrestin.ro/actualizare-radio/<slug>/<code>/ (stations) and
/actualizare-producator/<slug>/<code>/ (music producers); they read and write through
/api/v1/agreements/<code>/ (views/agreements_api.py).
"""
import re
from dataclasses import dataclass, field

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.validators import URLValidator, validate_email
from django.db import IntegrityError, transaction
from django.utils import timezone

from ..models import (
    Agreement, AgreementAnswer, AgreementKind, AgreementStatus, ContactKind, ContactMessage, Decision, OwnerType,
    Stations,
)
from . import agreement_artwork, agreement_changes, agreement_terms as terms, station_platforms
from .contact_form import clean_text

DEFAULT_COUNTRY = 'România'
DIRECT_STREAM_TYPE = 'direct_stream'

# name: (max length, kind). Kinds: text, multiline, email, url, owner_type.
COMMON_FIELDS = {
    'name': (200, 'text'),
    'website': (300, 'url'),
    'public_email': (254, 'email'),
    'owner_type': (16, 'owner_type'),
    'legal_name': (200, 'text'),
    'tax_id': (40, 'text'),
    'registration_number': (80, 'text'),
    'address': (300, 'text'),
    'country': (100, 'text'),
    'rights_info': (1000, 'multiline'),
    'representative_name': (100, 'text'),
    'representative_role': (100, 'text'),
    'representative_email': (254, 'email'),
    'representative_phone': (40, 'text'),
    'notes': (2000, 'multiline'),
    'decline_reason': (2000, 'multiline'),
}
# Each kind's own fields, and which of them it must fill in to accept.
OWN_FIELDS = {
    AgreementKind.STATION: ({'stream_url': (500, 'url')}, ('stream_url',)),
    AgreementKind.PRODUCER: ({'catalogue': (2000, 'multiline')}, ('catalogue',)),
}
ACCEPT_REQUIRED = ('name', 'owner_type', 'legal_name', 'address', 'country', 'representative_name',
                   'representative_email')
# Required unless the owner is an individual.
ENTITY_REQUIRED = ('tax_id', 'representative_role')
DECLINE_REQUIRED = ('representative_name', 'representative_email')
DECLINE_FIELDS = ('name', 'representative_name', 'representative_role', 'representative_email',
                  'representative_phone', 'decline_reason')

_url_validator = URLValidator(schemes=['http', 'https'])
# The page's random browser session id (crypto.randomUUID()); anything else is dropped.
SESSION_ID = re.compile(r'^[A-Za-z0-9-]{8,64}$')


def fields_of(kind: str) -> dict:
    return {**COMMON_FIELDS, **OWN_FIELDS[kind][0]}


# Creating requests ---------------------------------------------------------------------------------------

def for_station(station: Stations) -> Agreement:
    """The station's agreement, created (addressed to the station's email) the first time."""
    existing = Agreement.objects.filter(station=station).first()
    if existing:
        return existing
    try:
        with transaction.atomic():
            return Agreement.objects.create(
                kind=AgreementKind.STATION, station=station, title=station.title,
                send_to=_first_email(station.email),
            )
    except IntegrityError:  # created meanwhile
        return Agreement.objects.get(station=station)


def create_missing() -> int:
    """An agreement for every public, enabled station that has none; returns how many were created."""
    stations = Stations.objects.filter(disabled=False, is_public=True, agreement__isnull=True)
    return sum(1 for station in stations if for_station(station))


def regenerate_code(agreement: Agreement) -> str:
    """A new secret link; the old one stops working at once."""
    for _attempt in range(5):
        try:
            with transaction.atomic():
                agreement.code = Agreement._meta.get_field('code').default()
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

def prefill(agreement: Agreement) -> dict:
    """The form's starting values: the last answer, else what we know (the station, the producer's name)."""
    names = fields_of(agreement.kind)
    last = agreement.latest_answer
    if last is not None:
        # A reason belongs to the answer it came with.
        return {name: '' if name == 'decline_reason' else getattr(last, name) for name in names}

    values = {name: '' for name in names}
    values.update(name=agreement.title, country=DEFAULT_COUNTRY, representative_email=agreement.send_to)
    station = agreement.station
    if station is not None:
        values.update(
            name=station.title,
            website=station.website or '',
            public_email=_first_email(station.email),
            stream_url=next(iter(station_stream_urls(station)), ''),
        )
        _prefill_from_contact_message(station, values)
    return values


def station_stream_urls(station: Stations) -> list[str]:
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


def page_data(agreement: Agreement) -> dict:
    """What GET /api/v1/agreements/<code>/ returns."""
    station = agreement.station
    pictured = station or agreement.artist
    last = agreement.latest_answer
    kind_terms = terms.terms_for(agreement)
    return {
        'kind': agreement.kind,
        'status': agreement.status,
        'subject': {
            'title': station.title if station else agreement.title,
            'thumbnail_url': (pictured.thumbnail_url or '') if pictured else '',
        },
        'values': prefill(agreement),
        'answer': {'decision': last.decision, 'at': last.created_at.isoformat()} if last else None,
        # A new logo sent before and not reviewed yet: the page shows it (API .../artwork/?v=pending).
        'artwork': {'pending': agreement_artwork.pending_answer(agreement) is not None},
        'consents': terms.consents_shown(agreement),
        'terms': {
            'version': kind_terms.version,
            'url': terms.terms_url(agreement),
            'privacy_url': terms.privacy_url(),
            'operator': terms.OPERATOR_NAME,
            'contact_email': terms.CONTACT_EMAIL,
        },
    }


def mark_opened(agreement: Agreement):
    now = timezone.now()
    updates = {'last_opened_at': now}
    if agreement.first_opened_at is None:
        updates['first_opened_at'] = now
    if agreement.status in (AgreementStatus.NOT_SENT, AgreementStatus.SENT):
        updates['status'] = AgreementStatus.OPENED
    Agreement.objects.filter(pk=agreement.pk).update(**updates)
    for name, value in updates.items():
        setattr(agreement, name, value)


# Answers --------------------------------------------------------------------------------------------------

@dataclass
class Answer:
    decision: str = ''
    values: dict = field(default_factory=dict)
    consents: list = field(default_factory=list)
    session_id: str = ''
    artwork: ContentFile | None = None  # a new logo, already made a square PNG
    keep_artwork: bool = False  # keep the new logo sent before, not reviewed yet
    errors: dict = field(default_factory=dict)


def validate(agreement: Agreement, post, files=None) -> Answer:
    """The page's answer (form fields, `consents` repeated per ticked key, an `artwork` file or
    `artwork_keep=1`), with {field: code} errors."""
    session_id = str(post.get('session_id', ''))
    answer = Answer(decision=post.get('decision', ''), session_id=session_id if SESSION_ID.match(session_id) else '')
    if answer.decision not in Decision.values:
        answer.errors['decision'] = 'invalid_choice'
        return answer

    names = fields_of(agreement.kind)
    for name, (max_length, kind) in names.items():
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
        _check_accept(agreement, post, answer)
        _check_artwork(post, files, answer)
    else:
        answer.values = {name: answer.values[name] if name in DECLINE_FIELDS else '' for name in names}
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


def _check_accept(agreement: Agreement, post, answer: Answer):
    required = [*ACCEPT_REQUIRED, *OWN_FIELDS[agreement.kind][1]]
    if answer.values['owner_type'] != OwnerType.INDIVIDUAL:
        required += ENTITY_REQUIRED
    _require(answer, required)
    answer.values['decline_reason'] = ''

    ticked = set(post.getlist('consents')) if hasattr(post, 'getlist') else set(post.get('consents', []))
    shown = terms.consents_shown(agreement)
    missing = [consent['key'] for consent in shown if consent['key'] not in ticked]
    if missing:
        answer.errors['consents'] = 'required'
        answer.errors.update({f'consent_{key}': 'required' for key in missing})
    answer.consents = [consent for consent in shown if consent['key'] in ticked]


def _check_artwork(post, files, answer: Answer):
    upload = files.get('artwork') if files else None
    if not upload:
        answer.keep_artwork = post.get('artwork_keep') == '1'
        return
    try:
        answer.artwork = agreement_artwork.clean_upload(upload)
    except agreement_artwork.ArtworkError as error:
        answer.errors['artwork'] = error.code


def _require(answer: Answer, names):
    for name in names:
        if not answer.values.get(name) and name not in answer.errors:
            answer.errors[name] = 'required'


def record(agreement: Agreement, answer: Answer, *, ip=None, country_code='', user_agent='') -> AgreementAnswer:
    """Stores the answer, unchanged from then on, and moves the agreement to Accepted or Declined. What it
    changes on the station waits for an admin's review (services/agreement_changes.py)."""
    kept = agreement_artwork.pending_answer(agreement) if answer.keep_artwork else None
    with transaction.atomic():
        stored = AgreementAnswer(
            agreement=agreement,
            decision=answer.decision,
            session_id=answer.session_id,
            consents=answer.consents,
            terms_version=terms.terms_for(agreement).version if answer.decision == Decision.ACCEPT else '',
            ip=ip,
            country_code=(country_code or '')[:2],
            user_agent=(user_agent or '')[:300],
            **answer.values,
        )
        if answer.artwork:
            stored.artwork.save(answer.artwork.name, answer.artwork, save=False)
        elif kept:
            stored.artwork.name = kept.artwork.name  # the same file: it was never reviewed
        stored.save()
        agreement.latest_answer = stored
        agreement.answered_at = stored.created_at
        agreement.status = AgreementStatus.ACCEPTED if answer.decision == Decision.ACCEPT else AgreementStatus.DECLINED
        agreement.to_review = agreement_changes.needs_review(stored)
        if agreement.station_id:
            agreement.title = agreement.station.title
        agreement.save(update_fields=['latest_answer', 'answered_at', 'status', 'to_review', 'title', 'updated_at'])
        if agreement.station_id:
            # The answer decides where the station shows, at once (a removal request: nowhere).
            station_platforms.refresh(agreement.station)
    return stored


# Sending --------------------------------------------------------------------------------------------------

def mark_sent(agreement: Agreement):
    """Counts a request email; an agreement nobody answered yet moves to Sent."""
    agreement.sent_count += 1
    agreement.last_sent_at = timezone.now()
    fields = ['sent_count', 'last_sent_at', 'updated_at']
    if agreement.status == AgreementStatus.NOT_SENT:
        agreement.status = AgreementStatus.SENT
        fields.append('status')
    agreement.save(update_fields=fields)
