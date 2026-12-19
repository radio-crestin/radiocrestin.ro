"""Agreements: creating the requests, what the party's page shows, and recording its answers.

A station agreement belongs to a station owner: one page for all its stations (docs/station-owner-agreements.md).
A music producer's covers the producer alone. The pages are www.radiocrestin.ro/actualizare-radio/<slug>/<code>/
(station owners) and /actualizare-producator/<slug>/<code>/ (music producers); they read and write through
/api/v1/agreements/<code>/ (views/agreements_api.py).
"""
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.validators import URLValidator
from django.db import IntegrityError, transaction
from django.utils import timezone

from ..models import (
    Agreement, AgreementAnswer, AgreementAnswerStation, AgreementKind, AgreementStatus, ContactKind, ContactMessage,
    LEGACY_COMPANY, Decision, OwnerType, StationOwner, Stations,
)
from . import (
    agreement_artwork, agreement_changes, agreement_terms as terms, contact_form, station_owners, station_platforms,
)
from .contact_form import clean_text

DEFAULT_COUNTRY = 'România'
DIRECT_STREAM_TYPE = 'direct_stream'
# How many stations an owner can ask us to add in one answer.
MAX_NEW_STATIONS = 5
# The contact messages made from those (ContactMessage.source).
NEW_STATION_SOURCE = 'update_page'

# name: (max length, kind). Kinds: text, multiline, email, url, phone, facebook, owner_type.
PUBLIC_DETAILS = {
    'name': (200, 'text'),
    'website': (300, 'url'),
    'public_email': (254, 'email'),
}
OWNER_FIELDS = {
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
COMMON_FIELDS = {**PUBLIC_DETAILS, **OWNER_FIELDS}
# Each kind's own fields on a one-party page (a producer's, and a station's before owners), and which of them it
# must fill in to accept.
OWN_FIELDS = {
    AgreementKind.STATION: (
        {'phone': (40, 'phone'), 'whatsapp': (40, 'phone'), 'facebook': (300, 'facebook'),
         'stream_url': (500, 'url')},
        ('stream_url',),
    ),
    AgreementKind.PRODUCER: ({'catalogue': (2000, 'multiline')}, ('catalogue',)),
}
# A station's details on its owner's page; its email, phone and WhatsApp are its own (empty: the owner's).
STATION_FIELDS = {
    'name': (200, 'text'),
    'website': (300, 'url'),
    'facebook': (300, 'facebook'),
    'stream_url': (500, 'url'),
    'public_email': (254, 'email'),
    'phone': (40, 'phone'),
    'whatsapp': (40, 'phone'),
}
STATION_REQUIRED = ('name', 'stream_url')
# What only the partner portal asks of a station (the website's page never did): its description, the description's
# button and its RSS feed. Empty, an answer leaves them as they are (agreement_changes).
STATION_DESCRIPTION_FIELDS = {
    'description': (2000, 'multiline'),
    'description_action_title': (100, 'text'),
    'description_link': (200, 'url'),
    'rss_feed': (200, 'url'),
}
PORTAL_STATION_FIELDS = {**STATION_FIELDS, **STATION_DESCRIPTION_FIELDS}
# The owner's public contacts, for the listeners of all its stations (`owner-<name>`).
OWNER_CONTACT_FIELDS = {'public_email': (254, 'email'), 'phone': (40, 'phone'), 'whatsapp': (40, 'phone')}
# No representative's email any more (the user, 2026-12-11); the old page may still send one: kept in the answer.
OWNER_ACCEPT_REQUIRED = ('owner_type', 'legal_name', 'country', 'representative_name')
ACCEPT_REQUIRED = ('name', *OWNER_ACCEPT_REQUIRED)
# Required unless the owner is an individual: who represents it. Its CUI, address and phone are optional (the user,
# 2026-12-12), as a person's.
ENTITY_REQUIRED = ('representative_role',)
DECLINE_REQUIRED = ('representative_name',)
# What the apps show of a station or producer: the only answers the page gets back (see prefill).
PUBLIC_FIELDS = ('name', 'website', 'public_email', 'phone', 'whatsapp', 'facebook', 'stream_url', 'catalogue')
DECLINE_FIELDS = ('name', 'representative_name', 'representative_role', 'representative_email',
                  'representative_phone', 'decline_reason')

_url_validator = URLValidator(schemes=['http', 'https'])
# A phone number as people write it: digits, spaces, + - . ( ) /, with 6 to 15 digits.
PHONE = re.compile(r'^\+?[\d\s().\-/]+$')
FACEBOOK_HOSTS = ('facebook.com', 'fb.com', 'fb.me')
FACEBOOK_PAGE = 'https://www.facebook.com/'

# The page's random browser session id (crypto.randomUUID()); anything else is dropped.
SESSION_ID = re.compile(r'^[A-Za-z0-9-]{8,64}$')


def fields_of(kind: str) -> dict:
    return {**COMMON_FIELDS, **OWN_FIELDS[kind][0]}


# Creating requests ---------------------------------------------------------------------------------------

def for_owner(owner: StationOwner) -> Agreement:
    """The owner's agreement, created the first time."""
    existing = Agreement.objects.filter(owner=owner).first()
    if existing:
        return existing
    try:
        with transaction.atomic():
            return Agreement.objects.create(kind=AgreementKind.STATION, owner=owner, title=owner.name)
    except IntegrityError:  # created meanwhile
        return Agreement.objects.get(owner=owner)


def for_station(station: Stations) -> Agreement:
    """The agreement of the station's owner (both made the first time: services/station_owners.owner_for)."""
    return for_owner(station_owners.owner_for(station))


def create_missing() -> int:
    """An owner for every public, enabled station without one, and an agreement for every owner of such a station
    that has none; returns how many agreements were created."""
    station_owners.create_missing()
    owners = StationOwner.objects.filter(
        agreement__isnull=True, stations__disabled=False, stations__is_public=True).distinct()
    return sum(1 for owner in owners if for_owner(owner))


def recipient(agreement: Agreement) -> str:
    """Where its request emails go: the owner's email, or the producer's."""
    return agreement.owner.email if agreement.owner_id else agreement.send_to


def address_to(chosen: list[Agreement], to: str):
    """Where the request emails go from now on (the signer's copy also goes there)."""
    for agreement in chosen:
        if agreement.owner_id:
            StationOwner.objects.filter(pk=agreement.owner_id).update(email=to)
            agreement.owner.email = to
        else:
            Agreement.objects.filter(pk=agreement.pk).update(send_to=to)
            agreement.send_to = to


def stations_of(agreement: Agreement) -> list[Stations]:
    return station_owners.stations_of(agreement.owner) if agreement.owner_id else []


def is_email(value: str) -> bool:
    return station_owners.is_email(value)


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


# What the page shows --------------------------------------------------------------------------------------

def prefill(agreement: Agreement) -> dict:
    """The form's starting values (`values`): only the public details (PUBLIC_FIELDS) of the producer, or of the
    owner's primary station (what the page before owners shows), from the last answer, else from what we know.
    Anyone holding the link sees them, so who owns the station and who answered (names, addresses, emails,
    phones) is never sent back: those fields start empty every time."""
    names = fields_of(agreement.kind)
    values = {name: '' for name in names}
    values['country'] = DEFAULT_COUNTRY
    if agreement.kind == AgreementKind.PRODUCER:
        last = agreement.latest_answer
        if last is not None:
            values.update({name: getattr(last, name) for name in PUBLIC_FIELDS if name in names})
        else:
            values['name'] = agreement.title
        return values

    stations = stations_of(agreement)
    values['name'] = agreement.title
    if stations:
        primary = stations[0]
        own = _station_values(primary, _answered_rows(agreement))
        # The page before owners edits the contacts the listeners see, the station's or its owner's.
        shown = {name: own[name] or station_owners.shown_contact(primary, name) for name in OWNER_CONTACT_FIELDS}
        values.update({**own, **shown})
    return values


def _answered_rows(agreement: Agreement) -> dict[int, AgreementAnswerStation]:
    """The latest accepted answer's stations, by station id."""
    last = agreement.latest_answer
    if last is None or last.decision != Decision.ACCEPT:
        return {}
    return {row.station_id: row for row in last.stations.all() if row.station_id is not None}


def _station_values(station: Stations, rows: dict, owner_contacts: dict | None = None) -> dict:
    """A station's starting values: from its part of the last answer, else from the station. Its contacts are its
    own: one that is the owner's anyway starts empty (it uses the owner's)."""
    row = rows.get(station.pk)
    if row is not None:
        return {name: getattr(row, name) for name in STATION_FIELDS}
    values = {
        'name': station.title,
        'website': station.website or '',
        'facebook': facebook_url(station.facebook_page_id),
        'stream_url': next(iter(station_stream_urls(station)), ''),
    }
    for name in OWNER_CONTACT_FIELDS:
        own = station_owners.own_contact(station, name)
        values[name] = '' if owner_contacts and own == owner_contacts.get(name) else own
    return values


def portal_station_values(station: Stations, rows: dict, owner_contacts: dict | None = None) -> dict:
    """The partner portal's: a station's starting values with its description, its button and its RSS feed (from
    its part of the last answer, else the station's: an answer before 2026-12-12 has none)."""
    row = rows.get(station.pk)
    described = {name: (getattr(row, name) if row is not None else '') or (getattr(station, name) or '')
                 for name in STATION_DESCRIPTION_FIELDS}
    return {**_station_values(station, rows, owner_contacts), **described}


# For the partner portal (superapp/apps/partners), which builds its answers from what stands.
answered_rows = _answered_rows
station_values = _station_values


def facebook_url(page_id: str | None) -> str:
    """The page's address from the station's Facebook page id (what follows facebook.com/)."""
    return FACEBOOK_PAGE + page_id.strip().strip('/') if page_id and page_id.strip() else ''


def facebook_page_id(url: str) -> str:
    """What follows facebook.com/ in a page's address: the station's Facebook page id."""
    parsed = urlsplit(url if '://' in url else f'https://{url}')
    return parsed.path.strip('/') + (f'?{parsed.query}' if parsed.query else '')


def station_stream_urls(station: Stations) -> list[str]:
    """The station's own stream addresses (not our HLS copies), in order, without repeats."""
    urls = [station.stream_url] + list(
        station.station_streams.filter(type=DIRECT_STREAM_TYPE, enabled=True).values_list('stream_url', flat=True)
    )
    return list(dict.fromkeys(url.strip() for url in urls if url and url.strip()))


def owner_contacts(agreement: Agreement, stations: list[Stations]) -> dict:
    """The owner's public contacts as its page starts them: from the last answer, else the owner's (or, while it
    has none, the most common among its stations)."""
    last = agreement.latest_answer
    if last is not None and last.decision == Decision.ACCEPT and last.owner_contacts is not None:
        return {name: last.owner_contacts.get(name, '') for name in OWNER_CONTACT_FIELDS}
    return station_owners.suggested_contacts(agreement.owner, stations)


def page_data(agreement: Agreement) -> dict:
    """What GET /api/v1/agreements/<code>/ returns (docs/station-owner-agreements.md)."""
    stations = stations_of(agreement)
    primary = stations[0] if stations else None
    pictured = primary or agreement.artist
    last = agreement.latest_answer
    kind_terms = terms.terms_for(agreement)
    if agreement.kind == AgreementKind.STATION:
        pending = primary is not None and agreement_artwork.pending_station(agreement, primary) is not None
    else:
        pending = agreement_artwork.pending_answer(agreement) is not None
    data = {
        'kind': agreement.kind,
        'status': agreement.status,
        'subject': {
            'title': agreement.owner.name if agreement.owner_id else agreement.title,
            'thumbnail_url': (pictured.thumbnail_url or '') if pictured else '',
        },
        'values': prefill(agreement),
        'answer': {'decision': last.decision, 'at': last.created_at.isoformat()} if last else None,
        # A new logo sent before and not reviewed yet: the page shows it (API .../artwork/?v=pending).
        'artwork': {'pending': pending},
        'consents': terms.consents_shown(agreement),
        'terms': {
            'version': kind_terms.version,
            'url': terms.terms_url(agreement),
            'privacy_url': terms.privacy_url(),
            'operator': terms.OPERATOR_NAME,
            'contact_email': terms.CONTACT_EMAIL,
        },
    }
    if agreement.owner_id:
        contacts = owner_contacts(agreement, stations)
        rows = _answered_rows(agreement)
        data['owner'] = {'name': agreement.owner.name, 'values': contacts}
        data['stations'] = [{
            'id': station.pk,
            'slug': station.slug,
            'title': station.title,
            'thumbnail_url': station.thumbnail_url or '',
            'artwork': {'pending': agreement_artwork.pending_station(agreement, station) is not None},
            'values': _station_values(station, rows, contacts),
            'remove': bool(rows.get(station.pk) and rows[station.pk].remove),
        } for station in stations]
        data['max_new_stations'] = MAX_NEW_STATIONS
    return data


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
class StationAnswer:
    station: Stations
    values: dict
    artwork: ContentFile | None = None  # a new logo, already made a square PNG
    keep_artwork: bool = False  # keep the new logo sent before, not reviewed yet
    remove: bool = False  # the owner asks us to take the station out


@dataclass
class Answer:
    decision: str = ''
    values: dict = field(default_factory=dict)
    consents: list = field(default_factory=list)
    session_id: str = ''
    artwork: ContentFile | None = None  # a producer's new picture, already made a square PNG
    keep_artwork: bool = False  # keep the new picture sent before, not reviewed yet
    owner_contacts: dict | None = None  # None: the page didn't ask (before owners)
    stations: list[StationAnswer] = field(default_factory=list)
    new_stations: list[contact_form.Result] = field(default_factory=list)
    errors: dict = field(default_factory=dict)


def validate(agreement: Agreement, post, files=None) -> Answer:
    """The page's answer, with {field: code} errors. An owner's page sends `stations` (its new format, in
    docs/station-owner-agreements.md); a producer's, and a station's before owners, send one party's form fields,
    `consents` repeated per ticked key, an `artwork` file or `artwork_keep=1`."""
    session_id = str(post.get('session_id', ''))
    answer = Answer(decision=post.get('decision', ''), session_id=session_id if SESSION_ID.match(session_id) else '')
    if answer.decision not in Decision.values:
        answer.errors['decision'] = 'invalid_choice'
        return answer
    if agreement.kind == AgreementKind.STATION and 'stations' in post:
        _validate_owner_page(agreement, post, files, answer)
        return answer

    names = fields_of(agreement.kind)
    answer.values = _read(post, names, '', answer)
    if answer.decision == Decision.ACCEPT:
        _require(answer, [*ACCEPT_REQUIRED, *OWN_FIELDS[agreement.kind][1], *_entity_required(answer)])
        answer.values['decline_reason'] = ''
        _check_consents(agreement, post, answer)
        answer.artwork, answer.keep_artwork = _artwork(post, files, '', answer)
    else:
        answer.values = {name: answer.values[name] if name in DECLINE_FIELDS else '' for name in names}
        _require(answer, DECLINE_REQUIRED)
    if agreement.kind == AgreementKind.STATION:
        _as_primary_station(agreement, answer)
    return answer


def _validate_owner_page(agreement: Agreement, post, files, answer: Answer):
    answer.values = _read(post, OWNER_FIELDS, '', answer)
    if answer.decision == Decision.DECLINE:
        answer.values = {name: answer.values[name] if name in DECLINE_FIELDS else '' for name in OWNER_FIELDS}
        _require(answer, DECLINE_REQUIRED)
        return
    answer.values['decline_reason'] = ''
    answer.owner_contacts = _read(post, OWNER_CONTACT_FIELDS, 'owner-', answer)
    shown = {int(value) for value in str(post.get('stations', '')).split(',') if value.strip().isdigit()}
    for station in stations_of(agreement):
        if station.pk not in shown:
            continue
        prefix = f'station-{station.pk}-'
        if post.get(prefix + 'remove') == '1':
            # Kept as it is now, as evidence of what we take out.
            answer.stations.append(StationAnswer(station, _station_values(station, {}), remove=True))
            continue
        values = _read(post, STATION_FIELDS, prefix, answer)
        _require(answer, [prefix + name for name in STATION_REQUIRED], values, prefix)
        artwork, keep = _artwork(post, files, prefix, answer)
        answer.stations.append(StationAnswer(station, values, artwork, keep))
    for index in range(MAX_NEW_STATIONS):
        prefix = f'new-{index}-'
        if not contact_form.has_new_station(post, files, prefix):
            continue
        result = contact_form.validate_new_station(post, files, prefix)
        answer.errors.update({prefix + name: code for name, code in result.errors.items()})
        answer.new_stations.append(result)
    _require(answer, [*OWNER_ACCEPT_REQUIRED, *_entity_required(answer)])
    _check_consents(agreement, post, answer)


def _as_primary_station(agreement: Agreement, answer: Answer):
    """The page before owners answers for the owner's primary station: its details become that station's part of
    the answer. A contact that is the owner's anyway stays the owner's."""
    stations = stations_of(agreement)
    if answer.decision != Decision.ACCEPT or not stations:
        return
    primary = stations[0]
    values = {name: answer.values.pop(name, '') for name in STATION_FIELDS}
    for name in OWNER_CONTACT_FIELDS:
        if values[name] and values[name] == getattr(agreement.owner, name):
            values[name] = ''
    answer.values.update({name: '' for name in STATION_FIELDS})
    answer.stations = [StationAnswer(primary, values, answer.artwork, answer.keep_artwork)]
    answer.artwork, answer.keep_artwork = None, False


def _read(post, specs: dict, prefix: str, answer: Answer) -> dict:
    """The fields `<prefix><name>`, cleaned; their errors go in answer.errors under the same names."""
    values = {}
    for name, (max_length, kind) in specs.items():
        value = clean_text(post.get(prefix + name, ''))
        if kind != 'multiline':
            value = ' '.join(value.split())
        if len(value) > max_length:
            answer.errors[prefix + name] = 'too_long'
        elif value:
            error = _check(kind, value)
            if error:
                answer.errors[prefix + name] = error
        if kind == 'email':
            value = value.lower()
        if kind in ('url', 'facebook') and value and '://' not in value:
            value = f'https://{value}'
        values[name] = value
    return values


def read_fields(post, specs: dict, prefix: str = '') -> tuple[dict, dict]:
    """The fields `<prefix><name>` of `specs`, cleaned as the page's are, and their {name: error code}."""
    answer = Answer()
    values = _read(post, specs, prefix, answer)
    return values, answer.errors


def _check(kind: str, value: str):
    if kind == 'email' and not is_email(value):
        return 'invalid_email'
    if kind == 'url':
        try:
            _url_validator(value if '://' in value else f'https://{value}')
        except ValidationError:
            return 'invalid_url'
    if kind == 'phone' and not _is_phone(value):
        return 'invalid_phone'
    if kind == 'facebook' and not _is_facebook_page(value):
        return 'invalid_facebook'
    if kind == 'owner_type' and value not in (*OwnerType.values, LEGACY_COMPANY):  # a page opened before 2026-12-11
        return 'invalid_choice'
    return None


def _is_phone(value: str) -> bool:
    return bool(PHONE.match(value)) and 6 <= sum(char.isdigit() for char in value) <= 15


def _is_facebook_page(value: str) -> bool:
    url = value if '://' in value else f'https://{value}'
    try:
        _url_validator(url)
    except ValidationError:
        return False
    parsed = urlsplit(url)
    host = (parsed.hostname or '').removeprefix('www.').removeprefix('m.').removeprefix('web.')
    return host in FACEBOOK_HOSTS and bool(parsed.path.strip('/'))


def _entity_required(answer: Answer) -> tuple:
    return () if answer.values.get('owner_type') == OwnerType.INDIVIDUAL else ENTITY_REQUIRED


def _check_consents(agreement: Agreement, post, answer: Answer):
    ticked = set(post.getlist('consents')) if hasattr(post, 'getlist') else set(post.get('consents', []))
    shown = terms.consents_shown(agreement)
    missing = [consent['key'] for consent in shown if consent['key'] not in ticked]
    if missing:
        answer.errors['consents'] = 'required'
        answer.errors.update({f'consent_{key}': 'required' for key in missing})
    answer.consents = [consent for consent in shown if consent['key'] in ticked]


def _artwork(post, files, prefix: str, answer: Answer) -> tuple[ContentFile | None, bool]:
    """A new logo (`<prefix>artwork`), or whether to keep the one sent before (`<prefix>artwork_keep=1`)."""
    upload = files.get(prefix + 'artwork') if files else None
    if not upload:
        return None, post.get(prefix + 'artwork_keep') == '1'
    try:
        return agreement_artwork.clean_upload(upload), False
    except agreement_artwork.ArtworkError as error:
        answer.errors[prefix + 'artwork'] = error.code
        return None, False


def _require(answer: Answer, names, values: dict | None = None, prefix: str = ''):
    values = answer.values if values is None else values
    for name in names:
        if not values.get(name.removeprefix(prefix)) and name not in answer.errors:
            answer.errors[name] = 'required'


def record(agreement: Agreement, answer: Answer, *, ip=None, country_code='', user_agent='',
           terms_version: str | None = None) -> AgreementAnswer:
    """Stores the answer, unchanged from then on, and moves the agreement to Accepted or Declined. What it
    changes on the stations waits for an admin's review (services/agreement_changes.py); the owner's private
    details are the owner's at once. Each station it asks us to add becomes a contact message. `terms_version`:
    the version the party accepted (the partner portal's); None, this kind's current one (TERMS)."""
    kept = agreement_artwork.pending_answer(agreement) if answer.keep_artwork else None
    kept_logos = {part.station.pk: agreement_artwork.pending_station(agreement, part.station)
                  for part in answer.stations if part.keep_artwork}
    with transaction.atomic():
        stored = AgreementAnswer(
            agreement=agreement,
            decision=answer.decision,
            session_id=answer.session_id,
            consents=answer.consents,
            terms_version=(terms_version or terms.terms_for(agreement).version)
            if answer.decision == Decision.ACCEPT else '',
            ip=ip,
            country_code=(country_code or '')[:2],
            user_agent=(user_agent or '')[:300],
            owner_contacts=answer.owner_contacts,
            **answer.values,
        )
        if answer.artwork:
            stored.artwork.save(answer.artwork.name, answer.artwork, save=False)
        elif kept:
            stored.artwork.name = kept.artwork.name  # the same file: it was never reviewed
        stored.save()
        for part in answer.stations:
            _record_station(stored, part, kept_logos.get(part.station.pk))
        if answer.new_stations:
            stored.new_stations = _ask_to_add(agreement, stored, answer.new_stations, ip, country_code, user_agent)
            stored.save(update_fields=['new_stations'])

        agreement.latest_answer = stored
        agreement.answered_at = stored.created_at
        agreement.status = AgreementStatus.ACCEPTED if answer.decision == Decision.ACCEPT else AgreementStatus.DECLINED
        agreement.to_review = agreement_changes.needs_review(stored)
        if agreement.owner_id:
            agreement.title = agreement.owner.name
        agreement.save(update_fields=['latest_answer', 'answered_at', 'status', 'to_review', 'title', 'updated_at'])
        if agreement.owner_id:
            if answer.decision == Decision.ACCEPT:
                station_owners.apply_legal_details(agreement.owner, stored)
            # The answer decides where its stations show, at once (a removal request: nowhere).
            for station in stations_of(agreement):
                station_platforms.refresh(station)
    return stored


def _record_station(stored: AgreementAnswer, part: StationAnswer, kept: AgreementAnswerStation | None):
    row = AgreementAnswerStation(answer=stored, station=part.station, remove=part.remove, **part.values)
    if part.artwork:
        row.artwork.save(part.artwork.name, part.artwork, save=False)
    elif kept is not None:
        row.artwork.name = kept.artwork.name  # the same file: it was never reviewed
    row.save()


def _ask_to_add(agreement: Agreement, stored: AgreementAnswer, results, ip, country_code, user_agent) -> list[dict]:
    """A "New station" contact message for each station to add, from the representative, linked to the owner;
    returns what the answer keeps as evidence."""
    added = []
    for result in results:
        details = {name: value for name, value in result.data.items() if value}
        from .agreement_emails import signer_address  # the partner's login, else the old page's address

        result.data.update(email=signer_address(stored), name=stored.representative_name,
                           phone=stored.representative_phone, source=NEW_STATION_SOURCE)
        message = contact_form.create(ContactKind.STATION, result, ip=ip, country=country_code or '',
                                      user_agent=user_agent)
        if agreement.owner_id:
            ContactMessage.objects.filter(pk=message.pk).update(station_owner=agreement.owner)
        added.append({**details, 'contact_message': message.pk})
    return added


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
