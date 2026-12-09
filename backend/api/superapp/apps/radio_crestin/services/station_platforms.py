"""Where a station shows (website, iPhone, Apple TV…): `Stations.platforms`, sent with every station.

A platform is left out when:
- the admin hid the station there (`Stations.hidden_platforms`);
- the station's latest answer declined (left out everywhere) or didn't allow that platform;
- the platform needs the station's permission (StationPlatformSettings) and the station hasn't allowed it yet.

The apps show a station only on the platforms it lists. A station that shows nowhere is left out of the
API's station lists, so app versions that don't read `platforms` yet don't show it either.
"""
from ..models import Decision, Platform, StationAgreement, StationPlatformSettings, Stations


def compute(station: Stations, agreement: StationAgreement | None, required: set[str]) -> list[str]:
    answer = agreement.latest_submission if agreement else None
    if answer is not None and answer.decision == Decision.DECLINE:
        return []
    allowed = set(answer.platforms) if answer is not None else None
    hidden = set(station.hidden_platforms or [])
    return [
        key for key in Platform.values
        if key not in hidden and (key in allowed if allowed is not None else key not in required)
    ]


def _required() -> set[str]:
    return set(StationPlatformSettings.load().permission_required_platforms or [])


def _agreement(station: Stations) -> StationAgreement | None:
    return StationAgreement.objects.select_related('latest_submission').filter(station=station).first()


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
