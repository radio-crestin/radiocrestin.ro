"""Which of its stations a station owner still has to review (the user, 2026-12-11: "in the table the station needs a
review"): a station needs it until its owner saves its details (the edit drawer, views/stations.py) or confirms they
are correct ("Datele sunt corecte" on the station page). Each is a StationReview row, per station and agreement, so a
station given to another owner needs that owner's review.

One definition for: My stations' "To review" tab and column (`needs_review_q`, `annotate`), the station page's
review and its progress (`is_pending`, `progress`), Home's card and the sidebar's count by "My stations" (`count`,
cached per owner, forgotten when a station is reviewed, saved or deleted)."""
from dataclasses import dataclass, field

from django.core.cache import cache
from django.db.models import Exists, OuterRef, Q
from django.utils.translation import ngettext

from superapp.apps.radio_crestin.models import Stations

from ..models import PartnerAccount, StationReview, StationReviewKind
from .evidence import Evidence

COUNT_CACHE_SECONDS = 600  # the sidebar draws it on every page


def reviewed() -> Exists:
    """On Stations: its owner's agreement reviewed it (an annotation, or negated in a filter)."""
    return Exists(StationReview.objects.filter(station=OuterRef('pk'), agreement=OuterRef('owner__agreement')))


def needs_review_q() -> Q:
    """On Stations: its owner's agreement has no review of it. My stations' "To check" tab (QuickFilter 'to_check'),
    or `.filter(needs_review_q())`."""
    return Q(~reviewed())


def annotate(queryset):
    """Stations with `needs_review` (one EXISTS per row), for a column."""
    return queryset.annotate(needs_review=~reviewed())


def is_pending(station: Stations) -> bool:
    agreement = getattr(station.owner, 'agreement', None) if station.owner_id else None
    return agreement is not None and not StationReview.objects.filter(station=station, agreement=agreement).exists()


ORDER = ('station_order', 'title')  # the order the owner checks its stations in (the guide, "Next station")


def pending(owner) -> list:
    """The owner's active stations that need its review, in their order."""
    if owner is None:
        return []
    return list(Stations.objects.filter(owner=owner, disabled=False).filter(needs_review_q()).order_by(*ORDER))


def next_pending(owner):
    """The next station to check ("Next station →"), in the guide's order; None once each is checked."""
    found = pending(owner)
    return found[0] if found else None


def progress(owner) -> tuple[int, int]:
    """(how many of the owner's active stations it reviewed, how many it has): "2 of 5 stations checked"."""
    if owner is None:
        return 0, 0
    total = Stations.objects.filter(owner=owner, disabled=False).count()
    return max(total - count(owner), 0), total


def progress_words(checked: int, total: int) -> str:
    """The one way every page says it: "1 of 3 stations checked" (the station's page, My stations, Home)."""
    return ngettext('%(checked)d of %(count)d station checked', '%(checked)d of %(count)d stations checked',
                    total) % {'checked': checked, 'count': total}


@dataclass
class Guide:
    """The owner's first steps with its stations, until each is checked (My stations and Home show it): every active
    station in the guide's order with whether it is checked, and the next one to check."""

    stations: list = field(default_factory=list)  # [(station, checked)]

    @property
    def total(self) -> int:
        return len(self.stations)

    @property
    def checked(self) -> int:
        return sum(1 for _, done in self.stations if done)

    @property
    def left(self) -> int:
        return self.total - self.checked

    @property
    def next(self):
        return next((station for station, done in self.stations if not done), None)

    @property
    def words(self) -> str:
        return progress_words(self.checked, self.total)

    @property
    def percent(self) -> float:
        return 100 * self.checked / self.total if self.total else 0


def guide(owner) -> Guide | None:
    """The owner's stations as a checklist while one of them waits for its review; None once each is checked (or
    with none). One query."""
    if owner is None or not count(owner):
        return None
    stations = list(annotate(Stations.objects.filter(owner=owner, disabled=False)).order_by(*ORDER))
    found = Guide([(station, not station.needs_review) for station in stations])
    return found if found.left else None


def count_key(owner_id: int) -> str:
    return f'partners:stations-to-review:{owner_id}'


def count(owner) -> int:
    if owner is None:
        return 0
    return cache.get_or_set(count_key(owner.pk), lambda: len(pending(owner)), COUNT_CACHE_SECONDS)


def forget(owner_id: int | None):
    if owner_id:
        cache.delete(count_key(owner_id))


def record(account: PartnerAccount, station: Stations, kind: str, evidence: Evidence) -> StationReview:
    """The owner reviewed `station`: saved its details (StationReviewKind.SAVED) or confirmed them (CONFIRMED)."""
    review = StationReview.objects.create(
        agreement=account.agreement, station=station, kind=kind, email=evidence.email or account.user.email or '',
        reviewed_by=evidence.user if getattr(evidence.user, 'pk', None) else None, ip=evidence.ip,
        user_agent=evidence.user_agent[:300], session_id=evidence.session_id[:64],
    )
    forget(station.owner_id)
    return review


def confirm(account: PartnerAccount, station: Stations, evidence: Evidence) -> StationReview:
    return record(account, station, StationReviewKind.CONFIRMED, evidence)
