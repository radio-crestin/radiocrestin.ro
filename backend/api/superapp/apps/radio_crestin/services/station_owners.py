"""Station owners: a station's owner (found or made), its stations, its public contacts, and putting stations under
one owner (docs/station-owner-agreements.md)."""
from collections import Counter

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.dispatch import Signal

from ..models import LEGAL_FIELDS, PUBLIC_CONTACT_FIELDS, StationOwner, Stations, owner_type_of
from . import station_platforms, web_deploy

# Stations changed owner (`moved`): `owner_ids`, every owner that lost or got one. The partners app forgets those
# owners' counts ("My stations" to check, unopened reviews).
owners_changed = Signal()

# The owner's public contacts and the station's own field for each.
STATION_FIELD = {'public_email': 'email', 'phone': 'phone', 'whatsapp': 'whatsapp'}


def first_email(text: str) -> str:
    """The first valid address of a list ("a@x.ro; b@y.ro"), lowercased; '' when there is none."""
    for candidate in (text or '').replace(';', ',').replace(' ', ',').split(','):
        candidate = candidate.strip()
        if candidate and is_email(candidate):
            return candidate.lower()
    return ''


def is_email(value: str) -> bool:
    try:
        validate_email(value)
    except ValidationError:
        return False
    return True


def stations_of(owner: StationOwner) -> list[Stations]:
    """Its stations that are not disabled, the one named like the owner first, then in the apps' order; the first
    is its primary station."""
    stations = list(owner.stations.filter(disabled=False).order_by('station_order', 'title'))
    return sorted(stations, key=lambda station: station.title.casefold() != owner.name.casefold())


def name_for(stations) -> str:
    """The words every title starts with, when at least two ("Aripi Spre Cer" for "Aripi Spre Cer Popular"…,
    "Radio Elim" for "Radio Elim Kids" and "Radio Elim Plus"), else the first station's title."""
    titles = [station.title.split() for station in stations]
    common = []
    for words in zip(*titles):
        if len({word.casefold() for word in words}) > 1:
            break
        common.append(words[0])
    name = ' '.join(common) if len(common) >= 2 else stations[0].title
    return name.strip(' -–·,')[:200]


def owner_for(station: Stations) -> StationOwner:
    """The station's owner. A station without one joins the owner that has its email, or gets a new owner, along
    with the other stations without an owner that have its email."""
    if station.owner_id:
        return station.owner
    email = first_email(station.email)
    with transaction.atomic():
        peers = [station]
        if email:
            others = Stations.objects.filter(owner__isnull=True, disabled=False).exclude(pk=station.pk)
            peers += [other for other in others.order_by('station_order', 'title') if first_email(other.email) == email]
        owner = StationOwner.objects.filter(email=email).order_by('pk').first() if email else None
        if owner is None:
            owner = StationOwner.objects.create(name=name_for(peers), email=email)
        _move(peers, owner)
    return owner


def create_missing() -> int:
    """An owner for every enabled, public station without one (stations with one email share it); returns how
    many owners were created."""
    before = StationOwner.objects.count()
    for station in Stations.objects.filter(disabled=False, is_public=True, owner__isnull=True).order_by(
            'station_order', 'title'):
        station.refresh_from_db(fields=['owner'])
        if station.owner_id is None:
            owner_for(station)
    return StationOwner.objects.count() - before


def put_under(owner: StationOwner, stations: list[Stations]) -> int:
    """Moves the stations to the owner. An owner left with no station, no answer and no notes is deleted (with its
    agreement, never sent); returns how many were."""
    left = {station.owner_id for station in stations if station.owner_id and station.owner_id != owner.pk}
    with transaction.atomic():
        _move(stations, owner)
        emptied = StationOwner.objects.filter(pk__in=left, stations__isnull=True, admin_notes='').exclude(
            agreement__answers__isnull=False)
        deleted = 0
        for empty in emptied:
            agreement = getattr(empty, 'agreement', None)
            if agreement is not None and agreement.sent_count == 0:
                agreement.delete()
            elif agreement is not None:
                continue
            empty.delete()
            deleted += 1
    return deleted


def _move(stations: list[Stations], owner: StationOwner):
    before = {station.owner_id for station in stations}
    Stations.objects.filter(pk__in=[station.pk for station in stations]).update(owner=owner)
    for station in stations:
        station.owner = owner
        station_platforms.refresh(station)
    # Stations without contacts of their own now show the owner's.
    web_deploy.schedule()
    moved(stations, before | {owner.pk})


def set_stations(owner: StationOwner, chosen) -> tuple[list[Stations], list[Stations]]:
    """The owner's stations become `chosen` (the agreement's and the owner's page): a station chosen moves here from
    its owner, if it had one; a station the owner had and isn't chosen is left without an owner (allowed: "Update
    email" or another owner's page gives it one). Returns (added, removed)."""
    chosen = list(chosen)
    keep = {station.pk for station in chosen}
    with transaction.atomic():
        removed = list(owner.stations.exclude(pk__in=keep))
        added = [station for station in chosen if station.owner_id != owner.pk]
        for station in removed:
            change_owner(station, None)
        for station in added:
            change_owner(station, owner)
    return added, removed


def change_owner(station: Stations, owner: StationOwner | None):
    """One station to `owner` (None: none). Saves the owner alone, so a scraper's latest rows saved meanwhile stay;
    its signals rebuild the website and call `moved`."""
    station.owner = owner
    station.save(update_fields=['owner'])
    station_platforms.refresh(station)


def moved(stations: list[Stations], owner_ids: set):
    """After stations changed owner (`owner_ids`: the owners before and after), what hung on the owner they left:
    - its agreement's answer waiting for review no longer offers changes to them (agreement_changes.changes), so
      "Changes to review" is worked out again, for the new owner's too (a station coming back offers its own again);
    - the old owner's announcements stop showing inside them (an owner's announcement is for its own stations);
    - the owners' cached counts are forgotten (`owners_changed`: the partners app).
    The rest follows the owner by itself: who sees a station in the partner portal, the update email and page
    (they list the owner's stations as they are), its review in "My stations" (per station and agreement: the new
    owner checks it), its platforms (refreshed by the caller) and its contacts shown from the owner."""
    from ..models import Agreement, Announcement
    from . import agreement_changes

    owner_ids = {pk for pk in owner_ids if pk}
    if not stations or not owner_ids:
        return
    for agreement in Agreement.objects.select_related('latest_answer').filter(
            owner_id__in=owner_ids, latest_answer__isnull=False, latest_answer__reviewed_at__isnull=True):
        waiting = agreement_changes.needs_review(agreement.latest_answer)
        if waiting != agreement.to_review:
            agreement.to_review = waiting
            agreement.save(update_fields=['to_review', 'updated_at'])
    for station in stations:
        for announcement in Announcement.objects.filter(stations=station, owner__isnull=False).exclude(
                owner_id=station.owner_id):
            announcement.stations.remove(station)
    owners_changed.send(sender=StationOwner, owner_ids=owner_ids)


# Public contacts ---------------------------------------------------------------------------------------------

def own_contact(station: Stations, field: str) -> str:
    """The station's own public email, phone or WhatsApp ('' when it uses its owner's)."""
    value = getattr(station, STATION_FIELD[field]) or ''
    return first_email(value) if field == 'public_email' else value.strip()


def suggested_contacts(owner: StationOwner, stations: list[Stations]) -> dict:
    """The owner's public contacts; while it has none, the most common among its stations."""
    values = {}
    for field in PUBLIC_CONTACT_FIELDS:
        value = getattr(owner, field)
        if not value:
            counts = Counter(filter(None, (own_contact(station, field) for station in stations)))
            value = counts.most_common(1)[0][0] if counts else ''
        values[field] = value
    return values


def shown_contact(station: Stations, field: str) -> str:
    """What listeners see: the station's own, else its owner's."""
    own = getattr(station, STATION_FIELD[field]) or ''
    if own or station.owner_id is None:
        return own
    return getattr(station.owner, field) or ''


# After an answer ---------------------------------------------------------------------------------------------

def apply_legal_details(owner: StationOwner, answer):
    """The owner's legal details and representative, from its accepted answer (private, so not reviewed). An answer
    that says "company" (signed before 2026-12-11) makes an organization."""
    for field in LEGAL_FIELDS:
        setattr(owner, field, getattr(answer, field))
    owner.owner_type = owner_type_of(owner.owner_type)
    owner.save(update_fields=[*LEGAL_FIELDS, 'updated_at'])
