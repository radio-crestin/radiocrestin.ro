"""Where a station shows (website, iPhone, Apple TV…): `Stations.platforms`, sent with every station.

A platform is left out when:
- the admin hid the station there (`Stations.hidden_platforms`);
- the latest answer of the station's owner declined (left out everywhere);
- the platform needs the station's permission (StationPlatformSettings) and its owner hasn't accepted yet.

The apps show a station only on the platforms it lists. A station that shows nowhere is left out of the
API's station lists, so app versions that don't read `platforms` yet don't show it either.
"""
from ..models import Agreement, Decision, Platform, StationPlatformSettings, Stations


def compute(station: Stations, agreement: Agreement | None, required: set[str]) -> list[str]:
    answer = agreement.latest_answer if agreement else None
    if answer is not None and answer.decision == Decision.DECLINE:
        return []
    accepted = answer is not None
    hidden = set(station.hidden_platforms or [])
    return [key for key in Platform.values if key not in hidden and (accepted or key not in required)]


def waiting_for_owner():
    """Enabled stations whose owner hasn't answered yet (or that have no owner): kept off the platforms that need
    the station's permission (the settings page counts them)."""
    return Stations.objects.filter(disabled=False, owner__agreement__latest_answer__isnull=True)


def _required() -> set[str]:
    return set(StationPlatformSettings.load().permission_required_platforms or [])


def _agreement(station: Stations) -> Agreement | None:
    if station.owner_id is None:
        return None
    return Agreement.objects.select_related('latest_answer').filter(owner_id=station.owner_id).first()


def refresh(station: Stations, required: set[str] | None = None) -> bool:
    """Recomputes one station's platforms; True when they changed (saved, so the website rebuilds)."""
    platforms = compute(station, _agreement(station), _required() if required is None else required)
    if platforms == station.platforms:
        return False
    station.platforms = platforms
    station.save(update_fields=['platforms'])
    return True


def refresh_all() -> int:
    """Recomputes every station (after the settings change); returns how many changed."""
    required = _required()
    return sum(refresh(station, required) for station in Stations.objects.all())
