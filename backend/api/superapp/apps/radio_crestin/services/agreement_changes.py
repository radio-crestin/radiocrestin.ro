"""What an owner's answer would change on its stations and on its public contacts, and applying the changes an
admin approves.

An answer never changes a station by itself: the agreement is flagged `to_review`, and an admin applies the
changes it wants (or none). Stream addresses are only shown: they are changed by hand, in the station's streams,
because a wrong one stops the station playing. A change's key is `<station id>:<field>`, or `owner:<field>` for
the owner's public contacts. Applying tells the partner, in one email, once committed (partners
services/changes_live.py).
"""
import uuid
from dataclasses import dataclass

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext, gettext_lazy as _

from ..models import AgreementAnswer, AgreementAnswerStation, Decision, Stations
from . import agreements, station_owners

FIELDS = (
    # (answer field, label, station field)
    ('name', _('Name'), 'title'),
    ('website', _('Website'), 'website'),
    ('public_email', _('Public email'), 'email'),
    ('phone', _('Public phone'), 'phone'),
    ('whatsapp', _('WhatsApp'), 'whatsapp'),
    # The partner portal's (agreements.STATION_DESCRIPTION_FIELDS): empty changes nothing.
    ('description', _('Description'), 'description'),
    ('description_action_title', _('Description button text'), 'description_action_title'),
    ('description_link', _('Description button link'), 'description_link'),
    ('rss_feed', _('RSS feed'), 'rss_feed'),
)
CONTACTS = {'public_email': _('Public email'), 'phone': _('Public phone'), 'whatsapp': _('WhatsApp')}
FACEBOOK = 'facebook'
STATION_FIELD = {key: station_field for key, _label, station_field in FIELDS}
ARTWORK = 'artwork'
STREAM = 'stream_url'
REMOVE = 'remove'
OWNER = 'owner'


@dataclass(frozen=True)
class Change:
    key: str
    label: str
    current: str
    proposed: str
    can_apply: bool = True
    # Whose: the station's title, or the owner's name.
    group: str = ''
    # The answer's station row, for its new logo.
    row: int | None = None

    @property
    def target(self) -> str:
        """Whose change: 'owner', or the station's id."""
        return self.key.split(':', 1)[0]


def _same(key: str, current: str, proposed: str) -> bool:
    if key in ('website', 'description_link', 'rss_feed'):
        current, proposed = (_bare_site(value) for value in (current, proposed))
    # A description's line breaks and spaces, as the form cleans them, change nothing.
    return ' '.join(current.split()).casefold() == ' '.join(proposed.split()).casefold()


def _bare_site(url: str) -> str:
    url = url.strip().removeprefix('https://').removeprefix('http://').removeprefix('www.')
    return url.rstrip('/')


def changes(answer: AgreementAnswer) -> list[Change]:
    """What the answer changes: the owner's public contacts, then each station's details, compared with now."""
    if answer.decision != Decision.ACCEPT:
        return []
    found = _owner_changes(answer)
    # Before owners, the page sent only the contacts it had: an empty one changed nothing.
    clears_contacts = answer.owner_contacts is not None
    owner_id = answer.agreement.owner_id
    for row in answer.stations.select_related('answer', 'station', 'station__owner'):
        # A station given to another owner since: its new owner answers for it (services/station_owners.py moved).
        if row.station is not None and (owner_id is None or row.station.owner_id == owner_id):
            found += _station_changes(row, clears_contacts)
    return found


def _owner_changes(answer: AgreementAnswer) -> list[Change]:
    owner = answer.agreement.owner
    if owner is None or answer.owner_contacts is None:
        return []
    found = []
    for key, label in CONTACTS.items():
        proposed = (answer.owner_contacts.get(key) or '').strip()
        current = getattr(owner, key) or ''
        if not _same(key, current, proposed):
            found.append(Change(f'{OWNER}:{key}', str(label), current, proposed, group=owner.name))
    return found


def _station_changes(row: AgreementAnswerStation, clears_contacts: bool) -> list[Change]:
    station: Stations = row.station
    found = []

    def add(key, label, current, proposed, can_apply=True):
        found.append(Change(f'{station.pk}:{key}', str(label), current, proposed, can_apply, station.title, row.pk))

    if row.remove:
        if not station.disabled:
            add(REMOVE, _('Radio Creștin'), gettext('Shown'), gettext('Take it out (disable the station)'))
        return found

    for key, label, station_field in FIELDS:
        proposed = getattr(row, key).strip()
        if key in CONTACTS:
            own = station_owners.own_contact(station, key)
            if proposed == own or not (proposed or clears_contacts):
                continue
            # Empty: the owner's, as this answer gives it (applied with it), else as it is.
            given = row.answer.owner_contacts
            owners = given.get(key, '') if given is not None else getattr(station.owner, key, '')
            # Only what changes for the listeners: dropping its own for the same value of the owner's doesn't.
            if (proposed or owners).casefold() == (own or getattr(station.owner, key, '')).casefold():
                continue
            shown = proposed or gettext("The owner's: %(value)s") % {'value': owners or '-'}
            add(key, label, getattr(station, station_field) or '', shown)
            continue
        current = (getattr(station, station_field) or '').strip()
        if proposed and not _same(key, current, proposed):
            add(key, label, current, proposed)
    proposed_page = agreements.facebook_page_id(row.facebook) if row.facebook.strip() else ''
    if proposed_page and proposed_page.casefold() != (station.facebook_page_id or '').strip().strip('/').casefold():
        add(FACEBOOK, _('Facebook page'), agreements.facebook_url(station.facebook_page_id),
            agreements.facebook_url(proposed_page))
    if row.artwork:
        add(ARTWORK, _('Logo'), station.thumbnail_url or '', row.artwork.name)
    proposed_stream = row.stream_url.strip()
    current_streams = agreements.station_stream_urls(station)
    if proposed_stream and proposed_stream not in current_streams:
        add(STREAM, _('Stream URL'), '\n'.join(current_streams), proposed_stream, can_apply=False)
    return found


def needs_review(answer: AgreementAnswer) -> bool:
    return bool(changes(answer))


def _website(value: str) -> str:
    return value if value.startswith(('https://', 'http://')) else f'https://{value}'


def _apply_artwork(station: Stations, row: AgreementAnswerStation):
    with row.artwork.open('rb') as file:
        picture = ContentFile(file.read())
    station.thumbnail.save(f'{station.slug}-{uuid.uuid4().hex[:8]}.png', picture, save=False)


def apply(answer: AgreementAnswer, keys: set[str], user) -> list[str]:
    """Applies the chosen changes and closes the review; the others are dismissed. Returns the applied keys."""
    agreement = answer.agreement
    owner = agreement.owner
    rows = {str(row.station_id): row for row in answer.stations.select_related('station') if row.station_id is not None}
    touched, applied, done = {}, [], []
    with transaction.atomic():
        for change in changes(answer):
            if change.key not in keys or not change.can_apply:
                continue
            done.append(change)
            target, name = change.key.split(':', 1)
            if target == OWNER:
                setattr(owner, name, answer.owner_contacts.get(name, '').strip())
                touched[OWNER] = owner
            else:
                row = rows[target]
                station = touched.setdefault(target, row.station)
                _apply_to_station(station, row, name, change)
            applied.append(change.key)
        for target in touched.values():
            target.save()
        answer.reviewed_at = timezone.now()
        answer.reviewed_by = user if getattr(user, 'pk', None) else None
        answer.applied_fields = applied
        answer.save(update_fields=['reviewed_at', 'reviewed_by', 'applied_fields'])
        agreement.to_review = False
        agreement.title = owner.name if owner else agreement.title
        agreement.save(update_fields=['to_review', 'title', 'updated_at'])
    _tell_partner(agreement, done)
    return applied


def _tell_partner(agreement, done: list[Change]):
    """One email to the partner's login for this apply, after the commit (partners services/changes_live.py); none
    when nothing was applied. Its failure never undoes the changes."""
    from superapp.apps.partners.services import changes_live

    changes_live.queue(agreement, done)


def _apply_to_station(station: Stations, row: AgreementAnswerStation, name: str, change: Change):
    if name == REMOVE:
        station.disabled = True
    elif name == ARTWORK:
        _apply_artwork(station, row)
    elif name == 'website':
        station.website = _website(change.proposed)
    elif name == FACEBOOK:
        station.facebook_page_id = agreements.facebook_page_id(change.proposed)
    elif name in CONTACTS:
        setattr(station, STATION_FIELD[name], getattr(row, name).strip())  # empty: the owner's
    else:
        setattr(station, STATION_FIELD[name], change.proposed)
