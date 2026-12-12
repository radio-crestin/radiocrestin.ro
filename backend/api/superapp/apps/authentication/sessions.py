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
from django.utils.translation import ngettext, pgettext

STARTED_SESSION_KEY = "superapp_session_started"
ACTIVITY_SESSION_KEY = "superapp_session_activity"

MINUTE = 60
HOUR = 60 * MINUTE
DAY = 24 * HOUR
YEAR = 365 * DAY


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


def years(count: int) -> str:
    return ngettext("%(count)d year", "%(count)d years", count) % {"count": count}


def days(count: int) -> str:
    return ngettext("%(count)d day", "%(count)d days", count) % {"count": count}


def hours(count: int) -> str:
    return ngettext("%(count)d hour", "%(count)d hours", count) % {"count": count}


def minutes(count: int) -> str:
    return ngettext("%(count)d minute", "%(count)d minutes", count) % {"count": count}


UNITS = ((YEAR, years), (DAY, days), (HOUR, hours), (MINUTE, minutes))


def duration(seconds: int) -> str:
    """``seconds`` in words, in at most two units, the largest that fits and the next one when it isn't zero: years
    (of 365 days), days, hours, minutes. "1 year", "1 year 35 days", "1 day 2 hours", "1 hour 30 minutes"; what is
    under the second unit is left out. None reads "0 minutes", under a minute "1 minute"."""
    seconds = max(0, int(seconds))
    if seconds < MINUTE:
        return minutes(1 if seconds else 0)
    index = next(index for index, (size, _words) in enumerate(UNITS) if seconds >= size)
    size, words = UNITS[index]
    count, rest = divmod(seconds, size)
    if index + 1 == len(UNITS) or rest < UNITS[index + 1][0]:
        return words(count)
    smaller_size, smaller_words = UNITS[index + 1]
    # Translators: a duration in two units, the larger first, e.g. "2 days 3 hours".
    return pgettext("duration", "%(larger)s %(smaller)s") % {
        "larger": words(count),
        "smaller": smaller_words(rest // smaller_size),
    }
