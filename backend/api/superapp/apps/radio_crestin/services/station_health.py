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
