"""Who did something in the portal, kept with each decision and answer: IP, browser, browser session."""
from dataclasses import dataclass

from superapp.apps.radio_crestin.utils.client_request import client_country, client_ip, safe_ip

from . import accounts


@dataclass(frozen=True)
class Evidence:
    ip: str | None = None
    user_agent: str = ''
    session_id: str = ''
    country_code: str = ''
    user: object = None
    email: str = ''


def from_request(request) -> Evidence:
    user = request.user if request.user.is_authenticated else None
    return Evidence(
        ip=safe_ip(client_ip(request)) or None,
        user_agent=request.META.get('HTTP_USER_AGENT', '')[:300],
        session_id=accounts.session_id(request),
        country_code=(client_country(request) or '')[:2],
        user=user,
        email=(user.email or '') if user else '',
    )
