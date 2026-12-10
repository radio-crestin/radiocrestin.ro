"""Session limits: an idle timeout and an absolute lifetime for signed-in sessions.

- ``SUPERAPP_SESSION_IDLE_SECONDS`` (3600): a session without a request for that long is signed out.
- ``SUPERAPP_SESSION_ABSOLUTE_SECONDS`` (43200, 12 hours): a session is signed out that long after its sign-in,
  however active, so the person signs in again with both factors at least twice a day.

``None`` or ``0`` turns either off. Both timestamps live in the session itself (set at sign-in, the last request
written back at most once a minute), so they work with every session engine; with signed cookie sessions the
cookie is signed, so a browser can't change them. Sessions from before the limits count from their next request.
API requests authenticated by a token are not touched.

Django's own SESSION_COOKIE_AGE and SESSION_EXPIRE_AT_BROWSER_CLOSE still apply; the shorter limit wins.
"""

import time

from django.conf import settings

STARTED_SESSION_KEY = "superapp_session_started"
ACTIVITY_SESSION_KEY = "superapp_session_activity"


def idle_seconds() -> int:
    return int(getattr(settings, "SUPERAPP_SESSION_IDLE_SECONDS", 3600) or 0)


def absolute_seconds() -> int:
    return int(getattr(settings, "SUPERAPP_SESSION_ABSOLUTE_SECONDS", 12 * 3600) or 0)


def start(request) -> None:
    session = getattr(request, "session", None)
    if session is None:
        return
    now = int(time.time())
    session[STARTED_SESSION_KEY] = now
    session[ACTIVITY_SESSION_KEY] = now
