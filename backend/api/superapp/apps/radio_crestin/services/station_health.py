"""Which stations need someone to look at them, as conditions on `Stations` (the overview's "Stations needing
attention", the stations list's "Needs attention" tab).

A station is enabled (`disabled=False`) and has one issue, the most serious that applies:

- down: its latest uptime report says the stream fails (`is_up=False`);
- not reporting: no uptime report for NOT_REPORTING_AFTER (pods and the checker report at least every minute);
- no new song: a radio whose current song started over NO_NEW_SONG_AFTER ago (or never): its song info is stuck or
  missing. Playlists and TV have no song info, so they never get this one.

Uptime keeps each station's latest report (`StationsUptime` is one row per station) and `status_since`, when its
current state began (the uptime service moves it when the state flips), so a down station says for how long.
"""

from datetime import timedelta

from django.db.models import Case, F, IntegerField, Q, Value, When
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext

from ..models import StationKind

NOT_REPORTING_AFTER = timedelta(minutes=10)
NO_NEW_SONG_AFTER = timedelta(hours=2)
# A radio whose last song is older than this sends no titles at all (empty StreamTitles, no scraper): it stays in
# the list's "Needs attention", but the sidebar's badge counts only what changed lately (badge_q).
TITLES_GONE_AFTER = timedelta(days=7)

DOWN, NOT_REPORTING, NO_NEW_SONG = 1, 2, 3  # also the order of seriousness
LABELS = {DOWN: _("Down"), NOT_REPORTING: _("Not reporting"), NO_NEW_SONG: _("No new song")}
TONES = {DOWN: "bad", NOT_REPORTING: "warn", NO_NEW_SONG: "warn"}


def down_q() -> Q:
    return Q(latest_station_uptime__is_up=False)


def not_reporting_q(now=None) -> Q:
    cutoff = (now or timezone.now()) - NOT_REPORTING_AFTER
    return Q(latest_station_uptime__isnull=True) | Q(latest_station_uptime__timestamp__lt=cutoff)


def no_new_song_q(now=None) -> Q:
    cutoff = (now or timezone.now()) - NO_NEW_SONG_AFTER
    stuck = Q(latest_station_now_playing__isnull=True) | Q(latest_station_now_playing__timestamp__lt=cutoff)
    return Q(station_type=StationKind.RADIO) & stuck


def needs_attention_q(now=None) -> Q:
    """Enabled stations with an issue (the stations list's "Needs attention" tab)."""
    now = now or timezone.now()
    return Q(disabled=False) & (down_q() | not_reporting_q(now) | no_new_song_q(now))


def issue(now=None) -> Case:
    """The station's most serious issue (DOWN, NOT_REPORTING, NO_NEW_SONG), as an annotation."""
    now = now or timezone.now()
    return Case(
        When(down_q(), then=Value(DOWN)),
        When(not_reporting_q(now), then=Value(NOT_REPORTING)),
        When(no_new_song_q(now), then=Value(NO_NEW_SONG)),
        output_field=IntegerField(),
    )


def issue_since(now=None) -> Case:
    """When the issue began, as an annotation: when the station went down (its report's time for a row older than
    status_since), its last uptime report (not reporting; none when it never reported) or the current song's start
    (no new song)."""
    return Case(
        When(down_q(), then=Coalesce('latest_station_uptime__status_since', 'latest_station_uptime__timestamp')),
        When(not_reporting_q(now), then=F('latest_station_uptime__timestamp')),
        default=F('latest_station_now_playing__timestamp'),
    )


def stalled_q(now=None) -> Q:
    """A radio that had songs this week but none for NO_NEW_SONG_AFTER: its titles stopped lately."""
    now = now or timezone.now()
    return Q(station_type=StationKind.RADIO,
             latest_station_now_playing__timestamp__lt=now - NO_NEW_SONG_AFTER,
             latest_station_now_playing__timestamp__gte=now - TITLES_GONE_AFTER)


def badge_q(now=None) -> Q:
    """What the sidebar's Stations badge counts: down, not reporting, or titles stopped lately. A station that sends
    no titles at all is left out, so the badge goes back to zero once the real problems are fixed."""
    now = now or timezone.now()
    return Q(disabled=False) & (down_q() | not_reporting_q(now) | stalled_q(now))


def issue_of(station, now=None) -> int | None:
    """The station's most serious issue, from the rows the list already loaded (as `issue()` in SQL)."""
    now = now or timezone.now()
    uptime, playing = station.latest_station_uptime, station.latest_station_now_playing
    if station.disabled:
        return None
    if uptime is not None and not uptime.is_up:
        return DOWN
    if uptime is None or uptime.timestamp < now - NOT_REPORTING_AFTER:
        return NOT_REPORTING
    if station.station_type == StationKind.RADIO and (playing is None or playing.timestamp < now - NO_NEW_SONG_AFTER):
        return NO_NEW_SONG
    return None


def reason(station, now=None) -> str:
    """Why a station needs attention, with how long: "Down for 2 h", "Not reporting for 15 min", "No new song for
    3 weeks" ("" when it doesn't)."""
    now = now or timezone.now()
    issue = issue_of(station, now)
    if issue is None:
        return ''
    uptime, playing = station.latest_station_uptime, station.latest_station_now_playing
    since = {
        DOWN: uptime and (uptime.status_since or uptime.timestamp),
        NOT_REPORTING: uptime and uptime.timestamp,
        NO_NEW_SONG: playing and playing.timestamp,
    }[issue]
    words = LABELS[issue]
    how_long = lasted(since, now)
    return _('%(status)s for %(lasted)s') % {'status': words, 'lasted': how_long} if how_long else str(words)


def lasted(since, now=None) -> str:
    """How long a state has lasted, short: "45 min", "3 h", "2 days" ("" without a start)."""
    if since is None:
        return ''
    seconds = max((now or timezone.now()) - since, timedelta()).total_seconds()
    if seconds < 3600:
        minutes = max(round(seconds / 60), 1)
        return ngettext('%(count)d min', '%(count)d min', minutes) % {'count': minutes}
    if seconds < 2 * 86400:
        hours = round(seconds / 3600)
        return ngettext('%(count)d h', '%(count)d h', hours) % {'count': hours}
    days = round(seconds / 86400)
    return ngettext('%(count)d day', '%(count)d days', days) % {'count': days}
