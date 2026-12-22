"""What the station admins share: a station's state as one badge in words, its logo next to its name, a song with
its cover, times as "5 min ago", and the redirect of the lists that live on a station's page (ListOnStationPage).

Nothing here queries but stream_checks: it reads what the lists and record pages fetched (their select_related)."""
from dataclasses import dataclass
from datetime import datetime

from django.db import models
from django.db.models import Q
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format, number_format, time_format
from django.utils.html import format_html
from django.utils.http import urlencode
from django.utils.translation import gettext_lazy as _

from unfold.overrides import FORMFIELD_OVERRIDES_INLINE
from unfold.widgets import UnfoldAdminTextInputWidget

from superapp.apps.admin_portal.templatetags.ui import when

from ..models import StationKind
from ..services import station_health
from ..services.song_thumbnail import clean_song_thumbnail_url

# A radio whose song started this long ago, or that has no song, has stale metadata: its scraper or its stream's
# titles stopped (or repeat). The Overview's "no new song" (services/station_health.py), so both agree.
STALE_AFTER = station_health.NO_NEW_SONG_AFTER
# Its pod and the uptime task report every minute: no report for this long, and nothing is watching it (the Overview's).
NOT_REPORTING_AFTER = station_health.NOT_REPORTING_AFTER

# The setup records' text columns (an address, a name, a slug) hold one line: a one-line input, not a three-row box.
# An admin's formfield_overrides go over Unfold's; an inline's replace them, so it keeps Unfold's inline ones too.
ONE_LINE_TEXT = {models.TextField: {'widget': UnfoldAdminTextInputWidget}}
ONE_LINE_TEXT_INLINE = {**FORMFIELD_OVERRIDES_INLINE, **ONE_LINE_TEXT}

LIVE, DOWN, NOT_REPORTING, PRIVATE, DISABLED, UNCHECKED = (
    'live', 'down', 'not_reporting', 'private', 'disabled', 'unchecked')
# Unfold's label types (@display(label=...)), drawn as the theme's badges.
STATION_STATUS_LABELS = {
    LIVE: 'success', DOWN: 'danger', NOT_REPORTING: 'warning', PRIVATE: 'info', DISABLED: '', UNCHECKED: 'warning',
}
STATION_STATUS_WORDS = {
    LIVE: _('Live'), DOWN: _('Down'), NOT_REPORTING: _('Not reporting'), PRIVATE: _('Private'),
    DISABLED: _('Disabled'), UNCHECKED: _('Not checked'),
}


def not_reporting(uptime):
    """No uptime report at all, or none for NOT_REPORTING_AFTER (as the Overview's "Not reporting")."""
    return uptime is None or uptime.timestamp < timezone.now() - NOT_REPORTING_AFTER


def station_status(station):
    """(key, words): disabled first, then down (its latest uptime check failed), not reporting, private, not checked
    (checks are off and nothing else reports it), live; in the Overview's order (services/station_health.py)."""
    uptime = station.latest_station_uptime
    if station.disabled:
        key = DISABLED
    elif uptime is not None and not uptime.is_up:
        key = DOWN
    elif not_reporting(uptime):
        key = NOT_REPORTING
    elif not station.is_public:
        key = PRIVATE
    elif uptime_skipped(uptime):
        key = UNCHECKED
    else:
        key = LIVE
    if key == DOWN and uptime.status_since:
        return key, down_for(uptime)
    return key, STATION_STATUS_WORDS[key]


def status_with_since(station):
    """station_status, and for how long it has held where that is known: "Live for 3 h", "Not reporting for 2 h",
    "Down for 45 min" (the Stations list's badge and a station's header)."""
    key, words = station_status(station)
    uptime = station.latest_station_uptime
    lasted = ''
    if uptime is not None and key == LIVE:
        lasted = station_health.lasted(state_since(uptime))
    elif uptime is not None and key == NOT_REPORTING:
        lasted = station_health.lasted(uptime.timestamp)
    if lasted:
        words = _('%(status)s for %(lasted)s') % {'status': words, 'lasted': lasted}
    return key, words


def down_for(uptime):
    """"Down for 2 h", from when the station went down (the uptime row's status_since)."""
    return _('Down for %(lasted)s') % {'lasted': station_health.lasted(uptime.status_since)}


# The uptime task's report for a station whose checks are off: "up", 0 ms, never really checked.
SKIPPED = 'skipped'


def _skipped_q(prefix=''):
    return Q(**{f'{prefix}raw_data__0__method': SKIPPED})


def _skipped_uptimes():
    """The uptime rows nothing checked. As a subquery: a negated JSON path is NULL, not true, where it is missing (a
    pod's report is an object), which would leave those rows out too."""
    from ..models import StationsUptime

    return StationsUptime.objects.filter(_skipped_q()).values('pk')


def live_q():
    reported = timezone.now() - NOT_REPORTING_AFTER
    return Q(disabled=False, is_public=True, latest_station_uptime__is_up=True,
             latest_station_uptime__timestamp__gte=reported) & ~Q(latest_station_uptime__in=_skipped_uptimes())


def down_q():
    return Q(disabled=False, latest_station_uptime__is_up=False)


def stream_works_q():
    """Stations whose stream works now: up in a report of the last NOT_REPORTING_AFTER that something checked (as
    live_q, public or not: a partner's view of its stream)."""
    reported = timezone.now() - NOT_REPORTING_AFTER
    return Q(disabled=False, latest_station_uptime__is_up=True, latest_station_uptime__timestamp__gte=reported) & \
        ~Q(latest_station_uptime__in=_skipped_uptimes())


def stream_state(station):
    """The key of a station's stream (uptime_status's UP, DOWN, NOT_REPORTING, NOT_CHECKED, DISABLED), without a
    query: NOT_CHECKED when it was never checked."""
    uptime = station.latest_station_uptime
    if uptime is None:
        return NOT_CHECKED
    uptime.station = station
    return uptime_status(uptime)[0]


def stale_metadata_q():
    """Enabled radios with no new song for STALE_AFTER (the Overview's "no new song"), or none at all."""
    no_song = Q(station_type=StationKind.RADIO, latest_station_now_playing__song__isnull=True)
    return Q(disabled=False) & (station_health.no_new_song_q() | no_song)


def is_stale(now_playing):
    """A radio's now playing without a song, or whose song started over STALE_AFTER ago."""
    if now_playing.station.station_type != StationKind.RADIO:
        return False
    return now_playing.song_id is None or now_playing.timestamp < timezone.now() - STALE_AFTER


# Now playing rows ---------------------------------------------------------------------------------------------------

PLAYING, STALE, NO_SONG, ERROR, STATION_OFF = 'playing', 'stale', 'no_song', 'error', 'station_off'
NOW_PLAYING_LABELS = {PLAYING: 'success', STALE: 'warning', NO_SONG: 'warning', ERROR: 'danger', STATION_OFF: ''}
NOW_PLAYING_WORDS = {
    PLAYING: _('Playing'), STALE: _('Stale'), NO_SONG: _('No song'), ERROR: _('Error'), STATION_OFF: _('Station disabled'),
}


def now_playing_status(now_playing):
    """(key, words) of a station's now playing: its station disabled, an error, no song, stale, else playing."""
    if now_playing.station.disabled:
        key = STATION_OFF
    elif now_playing.error:
        key = ERROR
    elif now_playing.song_id is None:
        key = NO_SONG
    elif is_stale(now_playing):
        key = STALE
    else:
        key = PLAYING
    return key, NOW_PLAYING_WORDS[key]


def now_playing_stale_q():
    """Now playing rows of enabled radios with no song, or whose song started over STALE_AFTER ago."""
    since = timezone.now() - STALE_AFTER
    return Q(station__disabled=False, station__station_type=StationKind.RADIO) & (
        Q(song__isnull=True) | Q(timestamp__lt=since)
    )


# Uptime rows --------------------------------------------------------------------------------------------------------

UP, NOT_CHECKED = 'up', 'not_checked'
UPTIME_LABELS = {UP: 'success', DOWN: 'danger', NOT_REPORTING: 'warning', NOT_CHECKED: '', DISABLED: ''}
UPTIME_WORDS = {
    UP: _('Up'), DOWN: _('Down'), NOT_REPORTING: _('Not reporting'), NOT_CHECKED: _('Not checked'),
    DISABLED: _('Station disabled'),
}


def uptime_skipped(uptime):
    """Whether the latest report says nothing checked it (checks off, and no streaming pod reports it)."""
    raw = uptime.raw_data
    return isinstance(raw, list) and bool(raw) and isinstance(raw[0], dict) and raw[0].get('method') == SKIPPED


def uptime_status(uptime):
    """(key, words): a disabled station's, down, an old report (not reporting), one nothing checks (its report says
    "up" anyway), else up."""
    if uptime.station.disabled:
        key = DISABLED
    elif not uptime.is_up:
        key = DOWN
    elif not_reporting(uptime):
        key = NOT_REPORTING
    elif uptime_skipped(uptime):
        key = NOT_CHECKED
    else:
        key = UP
    return key, UPTIME_WORDS[key]


def state_since(uptime):
    """When the station's current state (up or down) began; None when not known or when nothing checks it."""
    if uptime.status_since is None or uptime_skipped(uptime):
        return None
    return uptime.status_since


def uptime_up_q():
    reported = timezone.now() - NOT_REPORTING_AFTER
    return Q(is_up=True, station__disabled=False, timestamp__gte=reported) & ~Q(pk__in=_skipped_uptimes())


def uptime_not_reporting_q():
    return Q(station__disabled=False, timestamp__lt=timezone.now() - NOT_REPORTING_AFTER)


def uptime_not_checked_q():
    return Q(station__disabled=False) & _skipped_q()


def not_reporting_q():
    """Enabled stations with no uptime report for NOT_REPORTING_AFTER, or none at all (the Overview's)."""
    return Q(disabled=False) & station_health.not_reporting_q()


def not_checked_q():
    """Enabled stations whose latest report says nothing checked them (checks off, no streaming pod)."""
    return Q(disabled=False, latest_station_uptime__in=_skipped_uptimes())


def pod_reported(uptime):
    """Whether the station's streaming pod sent the latest check (it does while it makes HLS segments)."""
    return isinstance(uptime.raw_data, dict) and uptime.raw_data.get('source') == 'ffmpeg_pod'


def uptime_checked_by(uptime):
    """Who checked the station last: its streaming pod (while it makes HLS segments), the uptime task, or nobody."""
    if pod_reported(uptime):
        return _('Its streaming pod')
    if uptime_skipped(uptime):
        return _('Nobody: uptime checks are off')
    return _('The uptime task')


def uptime_problem(uptime):
    """What a failed check said, in a line ("" when up)."""
    if uptime.is_up:
        return ''
    raw = uptime.raw_data
    first = raw[0] if isinstance(raw, list) and raw and isinstance(raw[0], dict) else raw if isinstance(raw, dict) else {}
    found = first.get('error') or first.get('reason') or first.get('status_code') or ''
    return str(found)[:300]


# The two streams of a station --------------------------------------------------------------------------------------

# health_server.py's words in a pod's report while the source sends silence.
SILENT = 'source silent'


@dataclass(frozen=True)
class StreamCheck:
    """Whether one of a station's two streams works: a key of UPTIME_LABELS, since when (up or down) or when it was
    checked, and what is wrong."""

    key: str
    since: datetime | None = None
    checked_at: datetime | None = None
    problem: str = ''


def _of_uptime(uptime):
    key, _words = uptime_status(uptime)
    return StreamCheck(key, state_since(uptime) if key in (UP, DOWN) else None, uptime.timestamp, uptime_problem(uptime))


def stream_checks(station):
    """{StreamCheckKind: StreamCheck}: the station's own stream, and our HLS of it when it has a pod (one query).

    Each is its own check (StationStreamCheck, every 5 minutes). Its pod's report knows more and sooner: a pod that
    says it is down is our HLS down, and when it is because the station sends silence, the station's stream too (its
    server still answers). Before a stream's first check, the station's uptime report stands for the stream it is of."""
    from ..models import StreamCheckKind

    uptime = station.latest_station_uptime
    if uptime is not None:
        uptime.station = station  # no query
    report = None if uptime is None else _of_uptime(uptime)
    of_pod = report is not None and pod_reported(uptime)
    pod_down = report if of_pod and report.key == DOWN and not not_reporting(uptime) else None
    rows = {row.kind: row for row in station.stream_checks.all()}
    found = {}
    for kind in StreamCheckKind:
        if kind == StreamCheckKind.HLS and not station.has_live_pod:
            continue
        row = rows.get(kind)
        if station.disabled:
            found[kind] = StreamCheck(DISABLED)
        elif pod_down and (kind == StreamCheckKind.HLS or SILENT in pod_down.problem):
            found[kind] = pod_down
        elif row is not None:
            late = row.checked_at < timezone.now() - NOT_REPORTING_AFTER
            key = NOT_REPORTING if late else UP if row.is_up else DOWN
            found[kind] = StreamCheck(key, None if late else row.status_since, row.checked_at, row.problem)
        elif report is not None and of_pod == (kind == StreamCheckKind.HLS):
            found[kind] = report
        else:
            found[kind] = StreamCheck(NOT_CHECKED)
    return found


# Cells --------------------------------------------------------------------------------------------------------------

def picture(url, size=24, alt=''):
    """A small square picture (a logo, a cover), or an empty tile of the same size where there is none."""
    sizes = {24: 'w-6 h-6', 32: 'w-8 h-8', 40: 'w-10 h-10', 64: 'w-16 h-16'}[size]
    if not url:
        return format_html('<span class="{} inline-block align-middle shrink-0 rounded-md bg-bg-sub" aria-hidden="true"></span>',
                           sizes)
    return format_html(
        '<img class="{} inline-block align-middle shrink-0 rounded-md object-cover" src="{}" width="{}" height="{}" '
        'alt="{}" loading="lazy">', sizes, url, size, size, alt)


def named(url, name, size=24):
    """A name after its picture, for a list's first column ("[logo] Aripi Spre Cer") or a page's title."""
    gap = 'gap-2' if size < 32 else 'gap-3'
    return format_html('<span class="inline-flex items-center {} min-w-0">{}<span class="truncate">{}</span></span>',
                       gap, picture(url, size), name)


def station_logo(station):
    return station.thumbnail_url or None


def station_named(station):
    return named(station_logo(station), station.title)


def song_words(song):
    """"Name — Artist" (the name alone without an artist), or "" without a song."""
    if song is None:
        return ''
    artist = song.artist.name if song.artist_id and song.artist else ''
    return f'{song.name} — {artist}' if artist else song.name


def song_cover(song, now_playing=None):
    """The song's cover as the apps show it: the now playing's, else the song's (station logos left out)."""
    url = getattr(now_playing, 'thumbnail_url', None) or (song.thumbnail_url if song is not None else None)
    return clean_song_thumbnail_url(url)


def latency(uptime):
    """An uptime check's latency in words ("3,792 ms"), or None when nothing was measured."""
    if uptime is None or not uptime.latency_ms or uptime.latency_ms <= 0:
        return None
    return _('%(ms)s ms') % {'ms': number_format(uptime.latency_ms, force_grouping=True)}


def order(value):
    """An order as people write it: 3, 2.5 (a float field; 3.0 is 3)."""
    if value is None:
        return None
    return int(value) if float(value).is_integer() else value


def ago(value):
    """"5 min ago" with the date and time on hover; "—" for none."""
    if not value:
        return None
    return when(value)


def clock(value):
    """When, as a clock reads it ("14:05" today, else the date and time), the whole date and time on hover; a list of
    songs reads down by their times."""
    if not value:
        return None
    local = timezone.localtime(value)
    shown = time_format(local) if local.date() == timezone.localdate() else date_format(local, 'SHORT_DATETIME_FORMAT')
    return format_html('<time class="tabular-nums" datetime="{}" title="{}">{}</time>', value.isoformat(),
                       date_format(local, 'DATETIME_FORMAT'), shown)


# Sections -----------------------------------------------------------------------------------------------------------

def relabel(form, labels):
    """Sentence-case labels on a form's fields whose models name them in Title Case ("Split Character"): renaming
    the model fields would need a migration. The record page reads the same labels."""
    for name, label in labels.items():
        if name in form.base_fields:
            form.base_fields[name].label = label
    return form


def titled(model, field_path, title):
    """A list_filter entry: the theme's filter for `field_path` (admin_portal.ui.filters) under `title`, the
    column's name or a plain one, not the field's verbose name ("Timestamp", "Station Type")."""
    from django.contrib.admin.utils import get_fields_from_path

    from superapp.apps.admin_portal.ui.filters import filter_for

    base = filter_for(get_fields_from_path(model, field_path)[-1])

    def __init__(self, *args, **kwargs):
        base.__init__(self, *args, **kwargs)
        self.title = title

    return field_path, type(f'Titled{base.__name__}', (base,), {'__init__': __init__})


class SearchWords:
    """One phrase for what a list's search finds (`ui_search_words`, "title, URL or station"): the search box says
    "Search by ..." and "No results" says "Try searching by ...", not the columns' names ("media url")."""
    ui_search_words = ''

    def get_ui_search_placeholder(self, request):
        if not self.ui_search_words:
            return super().get_ui_search_placeholder(request)
        return _('Search by %(fields)s') % {'fields': self.ui_search_words}

    def get_ui_search_hint(self, request):
        return str(self.ui_search_words) or super().get_ui_search_hint(request)


class ListOnStationPage:
    """Records shown on their station's page and in the Stations list (the user: "integrated in each station directly,
    no need for this admin page", "everything like this should have been moved in stations"): the list redirects.
    Filtered to a station, to that station's page; else to the page `elsewhere` names for another filter (a group's
    stations, a song's page); else to Stations, in the tab `stations_views` gives for this list's tab. The admin stays
    for the forms the page opens, the record pages and the permissions."""

    stations_views = {}  # this list's ?view= → the Stations list's

    def elsewhere(self, request):
        """The page another filter of this list leads to ("" for none)."""
        return ''

    def changelist_view(self, request, extra_context=None):
        station = request.GET.get('station__id__exact') or request.GET.get('station')
        if station and station.isdigit():
            return redirect('admin:radio_crestin_stations_change', int(station))
        found = self.elsewhere(request)
        if found:
            return redirect(found)
        stations = reverse('admin:radio_crestin_stations_changelist')
        view = self.stations_views.get(request.GET.get('view', ''))
        return redirect(f'{stations}?view={view}' if view else stations)

    def delete_model(self, request, obj):
        request._deleted_from_station = getattr(obj, 'station_id', None)
        super().delete_model(request, obj)

    def get_preserved_filters(self, request):
        """After a delete, back to the station's page (through the list, filtered to it), not the Stations list."""
        station = getattr(request, '_deleted_from_station', None)
        if station is not None:
            return urlencode({'_changelist_filters': f'station__id__exact={station}'})
        return super().get_preserved_filters(request)


def filtered_to(request, name):
    """The record id a list's filter names (`?<name>=<id>`), or None."""
    value = request.GET.get(name, '')
    return int(value) if value.isdigit() else None


def station_link(request, model_admin, station):
    """The station's page, for whoever may view it there ("" otherwise)."""
    station_admin = model_admin.admin_site._registry.get(type(station))
    if station_admin is None or not station_admin.has_view_permission(request, station):
        return ''
    return reverse(f'{model_admin.admin_site.name}:radio_crestin_stations_change', args=(station.pk,))
