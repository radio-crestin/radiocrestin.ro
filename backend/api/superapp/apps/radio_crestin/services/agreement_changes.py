"""What a station's answer would change on the station, and applying the changes an admin approves.

An answer never changes the station by itself: the agreement is flagged `to_review`, and an admin applies
the changes it wants (or none). Stream addresses are only shown: they are changed by hand, in the station's
streams, because a wrong one stops the station playing.
"""
import uuid
from dataclasses import dataclass

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from ..models import AgreementAnswer, Decision, Stations
from . import agreements

FIELDS = (
    # (answer field, label, station field)
    ('name', _('Name'), 'title'),
    ('website', _('Website'), 'website'),
    ('public_email', _('Public email'), 'email'),
    ('phone', _('Public phone'), 'phone'),
    ('whatsapp', _('WhatsApp'), 'whatsapp'),
)
FACEBOOK = 'facebook'
STATION_FIELD = {key: station_field for key, _label, station_field in FIELDS}
ARTWORK = 'artwork'
STREAM = 'stream_url'


@dataclass(frozen=True)
class Change:
    key: str
    label: str
    current: str
    proposed: str
    can_apply: bool = True


def _same(key: str, current: str, proposed: str) -> bool:
    if key == 'website':
        current, proposed = (_bare_site(value) for value in (current, proposed))
    return current.strip().casefold() == proposed.strip().casefold()


def _bare_site(url: str) -> str:
    url = url.strip().removeprefix('https://').removeprefix('http://').removeprefix('www.')
    return url.rstrip('/')


def changes(answer: AgreementAnswer) -> list[Change]:
    """What the answer changes on its station, compared with the station now."""
    station: Stations | None = answer.agreement.station
    if station is None or answer.decision != Decision.ACCEPT:
        return []
    found = []
    for key, label, station_field in FIELDS:
        proposed = getattr(answer, key).strip()
        current = (getattr(station, station_field) or '').strip()
        if proposed and not _same(key, current, proposed):
            found.append(Change(key, str(label), current, proposed))
    proposed_page = agreements.facebook_page_id(answer.facebook) if answer.facebook.strip() else ''
    if proposed_page and proposed_page.casefold() != (station.facebook_page_id or '').strip().strip('/').casefold():
        found.append(Change(FACEBOOK, str(_('Facebook page')), agreements.facebook_url(station.facebook_page_id),
                            agreements.facebook_url(proposed_page)))
    if answer.artwork:
        found.append(Change(ARTWORK, str(_('Logo')), station.thumbnail_url or '', answer.artwork.name))
    proposed_stream = answer.stream_url.strip()
    current_streams = agreements.station_stream_urls(station)
    if proposed_stream and proposed_stream not in current_streams:
        found.append(Change(STREAM, str(_('Stream URL')), '\n'.join(current_streams), proposed_stream,
                            can_apply=False))
    return found


def needs_review(answer: AgreementAnswer) -> bool:
    return bool(changes(answer))


def _website(value: str) -> str:
    return value if value.startswith(('https://', 'http://')) else f'https://{value}'


def _apply_artwork(station: Stations, answer: AgreementAnswer):
    with answer.artwork.open('rb') as file:
        picture = ContentFile(file.read())
    station.thumbnail.save(f'{station.slug}-{uuid.uuid4().hex[:8]}.png', picture, save=False)


def apply(answer: AgreementAnswer, keys: set[str], user) -> list[str]:
    """Applies the chosen changes to the station and closes the review; the others are dismissed."""
    agreement = answer.agreement
    station = agreement.station
    applied = []
    with transaction.atomic():
        for change in changes(answer):
            if change.key not in keys or not change.can_apply:
                continue
            if change.key == ARTWORK:
                _apply_artwork(station, answer)
            elif change.key == 'website':
                station.website = _website(change.proposed)
            elif change.key == FACEBOOK:
                station.facebook_page_id = agreements.facebook_page_id(change.proposed)
            else:
                setattr(station, STATION_FIELD[change.key], change.proposed)
            applied.append(change.key)
        if applied:
            station.save()
        answer.reviewed_at = timezone.now()
        answer.reviewed_by = user if getattr(user, 'pk', None) else None
        answer.applied_fields = applied
        answer.save(update_fields=['reviewed_at', 'reviewed_by', 'applied_fields'])
        agreement.to_review = False
        agreement.title = station.title if station else agreement.title
        agreement.save(update_fields=['to_review', 'title', 'updated_at'])
    return applied
