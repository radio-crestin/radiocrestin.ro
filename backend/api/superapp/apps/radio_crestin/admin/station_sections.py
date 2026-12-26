"""A station's page read at a glance: its sections, in the order staff look for things, and the header's facts.

The header says what the station is doing now and nothing a section says: its state and since when (the badge, and
"Private" beside a state that doesn't say it), its note for staff, its listeners and the song playing (a disabled
station plays nothing: no strip). Its type is the Station section's. Then one section per question, each a module with a list of labels and values and its own pencil (that
section's fields in the drawer), its tables right under it:

    Station          its name, its type and how often the apps refresh a playlist
    Listening        the stream, whether it and our HLS of it work (each checked apart), live transcoding, the HLS playlists and the player, the volume, the uptime check's
                     latency and problem; the streams (type, URL, order, health: edited, moved and added here) and a
                     playlist station's API and items
    Public details   what listeners see: site, contacts (else the owner's), Facebook, description, posts, logo
    Owner            who owns it, the agreement and what waits for review, the update link
    Metadata         how songs are detected; the last report: when, what sent it, the title received, everything it
                     sent (folded); the scrapers and the last 20 songs
    Platforms        visibility, where it shows and where it is hidden, its order; the groups
    Reviews          the rating, how many, the newest
    Technical        IDs and versions, folded

Every field of the edit form is a row of its fieldset's section ("—" when empty), so a section's pencil edits all of
it and nothing needs the whole form ("Edit station", in the header's "…"). Nothing is said twice: the header's state,
song and listeners aren't rows below. StationsAdmin.ui_record_context
(stations.py) builds them; `stations/sections.html` draws them.

A partner's station page (PartnerStationPage, for partners.PartnerStationAdmin) has the same header strip and
their own sections only: Public details, Listening (the stream and whether it works), Reviews (theirs) and
Statistics (a link to their numbers); no owner, metadata, platforms or technical details.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from django.db.models import Avg, Count
from django.urls import NoReverseMatch, reverse
from django.utils.formats import number_format
from django.utils.html import format_html, format_html_join
from django.utils.text import Truncator, capfirst
from django.utils.translation import gettext_lazy as _, ngettext

from superapp.apps.admin_portal.templatetags.ui import icon, pill, when
from superapp.apps.admin_portal.ui import containers, record
from superapp.apps.admin_portal.ui.pages import DetailRow
from superapp.apps.admin_portal.ui.record import time_html
from superapp.apps.admin_portal.ui.record_actions import edit_url

from ..forms.platform_choices import platforms_in_words
from ..models import Agreement, MetadataTimestampSource, Platform, Reviews, StationKind, StationPlatformSettings, StreamCheckKind
from . import station_display as show

# The fieldsets (the edit form) behind each section's pencil: StationsAdmin.fieldsets has them in this order.
STATION = _("Station")
LISTENING = _("Listening")
PUBLIC_DETAILS = _("Public details")
OWNER = _("Owner")
METADATA = _("Metadata")
PLATFORMS = _("Platforms")
REVIEWS = _("Reviews")
TECHNICAL = _("Technical")
STATISTICS = _("Statistics")
SECTIONS_TEMPLATE = 'admin/radio_crestin/stations/sections.html'


@dataclass(frozen=True)
class Row:
    """One label and its value (text or HTML; None: a muted "—"), with a line under it and a value to copy."""

    label: Any
    value: Any = None
    hint: Any = ''
    copy: str = ''


@dataclass(frozen=True)
class Link:
    label: Any
    href: str
    drawer: bool = False


@dataclass
class Section:
    key: str
    title: Any
    rows: list[Row] = field(default_factory=list)
    edit: str = ''  # the pencil: this section's fields, in a dialog (edit_container)
    edit_container: str = 'dialog'  # 'drawer': the pencil opens the whole form there
    edit_rows: str = ''  # the pencil's form's skeleton while it loads (admin_portal ui/containers.py skeleton)
    links: list[Link] = field(default_factory=list)
    empty: Any = ''  # said when there are no rows
    description: Any = ''  # a long text after the rows, folded after four lines
    tables: list[Any] = field(default_factory=list)  # the record page's table modules drawn under it
    folded: bool = False  # a disclosure, closed

    @property
    def edit_label(self):
        return _("Edit %(name)s") % {'name': str(self.title).lower()}


# Values --------------------------------------------------------------------------------------------------------------

def external(url, text=None):
    return format_html('<a class="el-link" href="{}" target="_blank" rel="noopener noreferrer">{}</a>', url,
                       text or url) if url else None


def on_off(value):
    return _("On") if value else _("Off")


def yes_no(value):
    return _("Yes") if value else _("No")


def seconds(value):
    """A number of seconds as people write it: "30 s", "−8.4 s", "0 s"."""
    if value is None:
        return None
    shown = int(value) if float(value).is_integer() else value
    return _("%(seconds)s s") % {'seconds': number_format(shown).replace('-', '−')}


def stars(value, decimals=1):
    """★ 4.6: a rating out of 5 (an average with one decimal; a review's stars without)."""
    return format_html('{} {}', icon('star', size=14), number_format(round(value, decimals), decimal_pos=decimals))


def rating_rows(station):
    """The station's public (verified) reviews: the average, how many, the newest; [] when none."""
    found = Reviews.objects.filter(station=station, verified=True).aggregate(count=Count('id'), rating=Avg('stars'))
    if not found['count']:
        return []
    newest = Reviews.objects.filter(station=station, verified=True).order_by('-created_at').first()
    return [
        Row(_("Rating"), format_html('{} {}', stars(found['rating']), _("out of 5"))),
        Row(_("Reviews"), ngettext('%(count)d review', '%(count)d reviews', found['count']) % {'count': found['count']}),
        Row(_("Newest"), format_html('{} · {}', stars(newest.stars, decimals=0), when(newest.created_at)),
            hint=Truncator(newest.message or '').chars(160)),
    ]


def with_owners(own, owners, theirs):
    """The station's own contact, else its owner's (said under it: `theirs`), else none."""
    if own:
        return own, ''
    if owners:
        return owners, theirs
    return None, ''


# The header ----------------------------------------------------------------------------------------------------------

def status_badge(station):
    """(tone, words): the list's status, and since when it holds where that is known ("Live for 3 h", "Not reporting
    for 2 h", "Down for 45 min")."""
    key, words = show.status_with_since(station)
    return show.STATION_STATUS_LABELS[key], words


def badges(station):
    """The header's badges: the station's state (the list's badge), and "Private" when that state is another one (a
    disabled or a down station may be private too)."""
    found = [status_badge(station)]
    if not station.is_public and show.station_status(station)[0] != show.PRIVATE:
        found.append((show.STATION_STATUS_LABELS[show.PRIVATE], show.STATION_STATUS_WORDS[show.PRIVATE]))
    return found


def title(station):
    """The header's name, after the station's logo when it has one."""
    return show.named(show.station_logo(station), station.title, size=32) if show.station_logo(station) else station.title


def tab_title(model_admin):
    """The browser tab: "<station> | Stations" (Django's "View station" / "Change station" says nothing more)."""
    return capfirst(model_admin.model._meta.verbose_name_plural)


def now_playing_of(station):
    now_playing = station.latest_station_now_playing
    if now_playing is not None and now_playing.station_id == station.pk:
        now_playing.station = station  # its status reads the station: no query
    return now_playing


def key_facts(model_admin, request, station):
    """The strip under the header: who listens now and what plays (with how fresh it is); Metadata says what reported
    it and what it sent. None for a disabled station: nothing plays, and its last report is old (Metadata has it)."""
    if station.disabled:
        return []
    now_playing = now_playing_of(station)
    song = now_playing.song if now_playing is not None else None
    listeners = now_playing.listeners if now_playing is not None else None
    playing = None
    if song is not None:
        cover = show.song_cover(song, now_playing)
        playing = format_html('{} {}', show.picture(cover, size=24), show.song_words(song)) if cover else \
            show.song_words(song)
        key, words = show.now_playing_status(now_playing)
        if key != show.PLAYING:
            playing = format_html('{} {}', playing, pill(show.NOW_PLAYING_LABELS[key], words))
    elif now_playing is not None:
        playing = format_html('<span class="el-muted">{}</span>', _("No song information"))
    started = show.ago(now_playing.timestamp) if song is not None else None
    url = record.related_link(model_admin, request, song) if song is not None else ''  # the song's page
    return [
        DetailRow(_("Listeners now"), number_format(listeners, force_grouping=True) if listeners is not None else None),
        DetailRow(_("Now playing"), playing, href=url),
        DetailRow(_("Started"), started),
    ]


# The sections --------------------------------------------------------------------------------------------------------

def with_rows(sections, adminform):
    """Each pencil's form's skeleton while it loads, from the page's own form (`adminform`): its fieldset's in the
    dialog, the whole form's in the drawer. The container opens at about its final height."""
    by_title = {str(fieldset.name): fieldset for fieldset in adminform}
    for section in sections:
        if not section.edit or section.edit_rows:
            continue
        if section.edit_container != 'dialog':
            section.edit_rows = containers.adminform_rows(adminform)
        elif str(section.title) in by_title:
            section.edit_rows = containers.adminform_rows(adminform, by_title[str(section.title)])
    return sections


def pencil(model_admin, request, station, fieldset):
    if not model_admin.has_change_permission(request, station):
        return ''
    return edit_url(model_admin, station, record.fieldset_slug(fieldset))


def station_section(model_admin, request, station):
    """The form's first fieldset read: its name, its type and how often the apps refresh a playlist."""
    refresh = station.playlist_refresh_seconds
    rows = [
        Row(_("Title"), station.title),
        Row(_("Type"), station.get_station_type_display()),
        Row(_("Apps refresh it every"), seconds(refresh) if refresh else None,
            hint='' if refresh else _("The apps' default: only while its page is open.")),
    ]
    return Section('station', STATION, rows, edit=pencil(model_admin, request, station, STATION))


def listening(model_admin, request, station, streaming_base, player_base, playlist_api, curl):
    rows = [Row(_("Stream URL"), external(station.stream_url), copy=station.stream_url),
            *stream_check_rows(station, _("The station's stream"), problems=True)]
    if station.has_live_pod:
        base = f'{streaming_base}/{station.slug}'
        playlists = [(_("AAC+"), f'{base}/aac/index.m3u8'), (_("Master"), f'{base}/master.m3u8'),
                     (_("Compatible"), f'{base}/index.m3u8')]
        rows += [
            Row(_("Live transcoding"), _("On")),
            Row(_("HLS playlists"), format_html_join('', '<div>{}: {}</div>',
                                                     ((label, external(url)) for label, url in playlists))),
            Row(_("Player"), external(f'{player_base}/{station.slug}/')),
        ]
    elif station.transcode_enabled:  # no pod: its player and playlists would answer 404
        rows.append(Row(_("Live transcoding"), _("On, without a pod"),
                        hint=f'{station.why_no_live_pod} {_("No HLS playlists and no player.")}'))
    else:
        rows.append(Row(_("Live transcoding"), _("Off"), hint=_("No HLS playlists and no player.")))
    rows.append(Row(_("Audio gain"), f'{station.audio_gain_db:+g} dB'.replace('-', '−') if station.audio_gain_db
                    else '0 dB'))
    rows.append(Row(_("Uptime checks"), _("On") if station.check_uptime else _("Off: no stream checks are running")))
    uptime = station.latest_station_uptime
    if uptime is not None:
        uptime.station = station  # no query
        since = show.state_since(uptime) if show.station_status(station)[0] in (show.LIVE, show.DOWN) else None
        if since is not None:  # the header says for how long; here, from when
            rows.append(Row(_("Since"), time_html(since)))
        rows += [
            Row(_("Latency"), show.latency(uptime)),
            Row(_("Checked"), show.ago(uptime.timestamp), hint=show.uptime_checked_by(uptime)),
        ]
        problem = show.uptime_problem(uptime)
        if problem:
            rows.append(Row(_("Problem"), problem))
        if uptime.raw_data:  # the whole check here: its list and page are no longer staff's way in
            rows.append(Row(_("Check report"), folded_json(uptime.raw_data, _("What the check found"))))
    if station.station_type == StationKind.PLAYLIST:
        rows += playlist_rows(station, playlist_api, curl)
    return Section('listening', LISTENING, rows, edit=pencil(model_admin, request, station, LISTENING))


def playlist_rows(station, endpoint, curl):
    if not station.playlist_api_key:
        return [Row(_("API key"), None, hint=_("The key is made when the station is saved."))]
    return [
        Row(_("Endpoint"), format_html('<span class="el-mono">POST {}</span>', endpoint)),
        Row(_("API key"), format_html('<span class="el-mono">{}</span>',
                                      Truncator(station.playlist_api_key).chars(12)),
            copy=station.playlist_api_key, hint=_("Authorizes playlist updates for this station only.")),
        Row(_("Example request"), format_html('<pre class="m-0 el-mono whitespace-pre-wrap break-words">{}</pre>', curl),
            copy=curl),
    ]


def public_details(model_admin, request, station, edit=None):
    owner = station.owner
    rows = [Row(_("Website"), external(station.website))]
    for label, own, owners in (
        (_("Email"), station.email, getattr(owner, 'public_email', '')),
        (_("Public phone"), station.phone, getattr(owner, 'phone', '')),
        (_("WhatsApp"), station.whatsapp, getattr(owner, 'whatsapp', '')),
    ):
        value, hint = with_owners(own, owners, _("The owner's: the station has none of its own"))
        rows.append(Row(label, value, hint=hint, copy=value or ''))
    page = station.facebook_page_id
    rows.append(Row(_("Facebook page"), external(f'https://www.facebook.com/{page}', page) if page else None))
    rows += staff_public_rows(station)
    edit = pencil(model_admin, request, station, PUBLIC_DETAILS) if edit is None else edit
    return Section('public', PUBLIC_DETAILS, rows, edit=edit, description=station.description or '')


def staff_public_rows(station):
    """The rest of Public details' fieldset, each field a row ("—" when empty); the description, when it has one,
    is the section's folded text after them."""
    uploaded = station.thumbnail.url if station.thumbnail else ''
    rows = [
        Row(_("Description button"), station.description_action_title or None),
        Row(_("Description link"), external(station.description_link)),
        Row(_("RSS feed"), external(station.rss_feed)),
        Row(_("Feature the latest post"), yes_no(station.feature_latest_post)),
        Row(_("Logo"), external(uploaded, _("View the logo")) if uploaded else None, hint=_("Uploaded") if uploaded else ''),
        Row(_("Logo URL"), external(station.thumbnail_url)),
    ]
    if not station.description:
        rows.append(Row(_("Description"), None))
    return rows


def owner(model_admin, request, station, can_view_agreements, update_page):
    """Who owns it; for staff who see agreements, its update link with the agreement's state, "Email" and "Review
    changes" (update_emails.update_page), and when the owner answered."""
    found = station.owner
    edit = pencil(model_admin, request, station, OWNER)
    if found is None:
        return Section('owner', OWNER, [Row(_("Owner"), None, hint=update_page)], edit=edit)  # "No owner yet: …"
    url = record.related_link(model_admin, request, found)
    rows = [Row(_("Owner"), format_html('<a class="el-link" href="{}">{}</a>', url, found) if url else str(found),
                hint=found.get_owner_type_display() if getattr(found, 'owner_type', '') else '')]
    if can_view_agreements:
        agreement = Agreement.objects.filter(owner=found).only('pk', 'answered_at').first()
        if agreement is not None:
            # Its agreement, where it stands: the partner's page, with its stations to change.
            link = reverse('admin:radio_crestin_agreement_change', args=(agreement.pk,))
            rows.append(Row(_("Agreement"), format_html('<a class="el-link" href="{}">{}</a>', link,
                                                        _("Open agreement")),
                            hint=_("Its stations can be changed there too.")))
        rows.append(Row(_("Update link"), update_page))
        if agreement is not None and agreement.answered_at:
            rows.append(Row(_("Answered"), time_html(agreement.answered_at)))
    return Section('owner', OWNER, rows, edit=edit)


def title_offset_hint(station):
    """Who sets the title offset: the station's audio (services/station_metadata_delay.py, and when it last did) or a
    person."""
    sign = _("Positive: titles arrive late; negative: early.")
    if not station.id3_metadata_delay_offset_auto:
        return format_html('{} {}', sign, _("Set by hand."))
    measured = station.id3_metadata_delay_offset_measured_at
    if measured is None:
        return format_html('{} {}', sign, _("Set from the audio once a song's recording is heard."))
    return format_html('{} {} {}', sign, _("Set from the audio:"), time_html(measured))


def metadata(model_admin, request, station):
    """How songs are detected, then the latest report: when, its state, what sent it, the title as received, its error
    and everything it sent (folded). The song, its listeners and when it started are the header's; the songs before
    it are the History table under it."""
    rows = [Row(_("Song changes detected by"), station.get_metadata_timestamp_source_display())]
    by_scrapers = station.metadata_timestamp_source == MetadataTimestampSource.SCRAPER
    rows.append(Row(_("Scraped every"), seconds(station.metadata_scrape_interval),
                    hint='' if by_scrapers else _("Used when song changes are detected by the scrapers.")))
    rows.append(Row(_("Title offset"), seconds(station.id3_metadata_delay_offset),
                    hint=title_offset_hint(station)))
    now_playing = now_playing_of(station)
    if now_playing is None:
        rows.append(Row(_("Last report"), None, hint=_("The scraper or stream reports what’s playing.")))
        return Section('metadata', METADATA, rows, edit=pencil(model_admin, request, station, METADATA))
    key, words = show.now_playing_status(now_playing)
    rows.append(Row(_("Last report"), format_html('{} {}', show.ago(now_playing.updated_at),
                                                  pill(show.NOW_PLAYING_LABELS[key], words))))
    raw = now_playing.raw_data
    source, answered = report_source(raw)
    if source:
        rows.append(Row(_("Source"), source, hint=answered))
    title = raw.get('raw_title') if isinstance(raw, dict) else None
    if title:
        rows.append(Row(_("Title received"), title, copy=title))
    if now_playing.error:
        rows.append(Row(_("Error"), format_html('<span class="el-mono whitespace-pre-wrap">{}</span>',
                                                Truncator(str(now_playing.error)).chars(400))))
    if raw:
        rows.append(Row(_("Raw metadata"), folded_json(raw, _("What the station sent"))))
    return Section('metadata', METADATA, rows, edit=pencil(model_admin, request, station, METADATA))


def report_source(raw):
    """(what sent the latest report, a line under it): the stream's titles (its streaming pod reads them) or the
    station's scrapers (how many answered); (None, '') when the report doesn't say."""
    if isinstance(raw, dict) and isinstance(raw.get('results'), list):
        count = len(raw['results'])
        return _("Scrapers"), ngettext('%(count)d scraper answered', '%(count)d scrapers answered', count) % {
            'count': count}
    if isinstance(raw, dict) and 'raw_title' in raw:
        return _("Stream title"), _("Its streaming pod reads the titles in the stream.")
    return None, ''


RAW_SHOWN = 4000  # characters of a report's raw data; a scraper's can be long


def folded_json(value, summary):
    """JSON, indented, in a disclosure (closed) that scrolls past 320 px."""
    text = json.dumps(value, indent=2, ensure_ascii=False, default=str)
    if len(text) > RAW_SHOWN:
        text = f'{text[:RAW_SHOWN]}\n…'
    return format_html(
        '<details class="group"><summary class="inline-flex items-center gap-1 cursor-pointer list-none el-linkish '
        '[&::-webkit-details-marker]:hidden"><span class="inline-flex transition-transform group-open:rotate-90">{}'
        '</span>{}</summary><pre class="el-log-pre mt-2" tabindex="0">{}</pre></details>',
        icon('chevron', size=14), summary, text)


def platforms(model_admin, request, station):
    devices = station.visible_to_devices.count() if not station.is_public else 0
    visibility = _("Public") if station.is_public else ngettext(
        'Private: %(count)d device sees it', 'Private: %(count)d devices see it', devices) % {'count': devices}
    rows = [
        Row(_("Enabled"), yes_no(not station.disabled),
            hint=_("The apps and the website leave it out.") if station.disabled else ''),
        Row(_("Visibility"), visibility),
        Row(_("Shows on"), platforms_in_words(station.platforms) if station.platforms else
            _("The API excludes this station because it’s hidden on all platforms or its owner requested removal.")),
    ]
    hidden = [str(label) for key, label in Platform.choices if key in set(station.hidden_platforms or ())]
    if hidden:
        rows.append(Row(_("Hidden on"), ', '.join(hidden)))
    waiting = waiting_platforms(station)
    if waiting:
        rows.append(Row(_("Waiting for its owner"), waiting,
                        hint=_("It shows there once its owner accepts (Configuration › Station platforms).")))
    rows.append(Row(_("Order"), show.order(station.station_order), hint=_("Lower comes first in the apps.")))
    url = platform_settings_url(model_admin, request) if waiting else ''
    links = [Link(_("Station platforms"), url)] if url else []
    return Section('platforms', PLATFORMS, rows, edit=pencil(model_admin, request, station, PLATFORMS), links=links)


def waiting_platforms(station) -> str:
    """The platforms a showing station is off only because its owner hasn't accepted yet: the ones it may show on
    (not hidden) but doesn't (services/station_platforms.py). No query: a station off everywhere is the "Shows on"
    row's to explain."""
    if not station.platforms:
        return ''
    hidden, shown = set(station.hidden_platforms or ()), set(station.platforms)
    return ', '.join(str(label) for key, label in Platform.choices if key not in hidden and key not in shown)


def platform_settings_url(model_admin, request) -> str:
    settings_admin = model_admin.admin_site._registry.get(StationPlatformSettings)
    if settings_admin is None or not settings_admin.has_view_permission(request):
        return ''
    return reverse(f'{model_admin.admin_site.name}:radio_crestin_stationplatformsettings_changelist')


def reviews(model_admin, request, station):
    rows = rating_rows(station)
    if not rows:
        return Section('reviews', REVIEWS, [], empty=_("No reviews yet."))
    list_url = reviews_list(model_admin, request, station)
    return Section('reviews', REVIEWS, rows, links=[Link(_("View reviews"), list_url)] if list_url else [])


def reviews_list(model_admin, request, station):
    site = model_admin.admin_site
    reviews_admin = site._registry.get(Reviews)
    if reviews_admin is None or not reviews_admin.has_view_permission(request):
        return ''
    try:
        return f"{reverse(f'{site.name}:radio_crestin_reviews_changelist')}?station__id__exact={station.pk}"
    except NoReverseMatch:
        return ''


def technical(model_admin, request, station):
    rows = [
        Row(_("ID"), format_html('<span class="el-mono">{}</span>', station.pk), copy=str(station.pk)),
        Row(_("Slug"), format_html('<span class="el-mono">{}</span>', station.slug), copy=station.slug),
        Row(_("Config version"), station.config_version,
            hint=_("Increases whenever the stream or metadata settings change, prompting the streaming pod to "
                   "reload them.")),
        Row(_("Latest uptime check"), latest_row(station.latest_station_uptime, 'timestamp')),
        Row(_("Latest now playing"), latest_row(station.latest_station_now_playing, 'timestamp')),
        Row(_("Created"), time_html(station.created_at)),
        Row(_("Updated"), time_html(station.updated_at)),
    ]
    return Section('technical', TECHNICAL, rows, edit=pencil(model_admin, request, station, TECHNICAL))


def latest_row(row, stamp):
    """The latest uptime check or now playing a station points to: "#123 · 5 min ago"; None without one."""
    if row is None:
        return None
    return format_html('<span class="el-mono">#{}</span> · {}', row.pk, show.ago(getattr(row, stamp)))


# A partner's station page ---------------------------------------------------------------------------------------------

STREAM_WORDS = {
    show.UP: _("Works"), show.DOWN: _("Doesn't work"), show.NOT_REPORTING: _("Not checked lately"),
    show.NOT_CHECKED: _("Not checked"), show.DISABLED: _("Station disabled"),
}


def stream_check_rows(station, own_label, problems=False):
    """A row for each way the station is heard, its own stream and our HLS of it: whether it works, and since when /
    when it was checked; for staff (`problems`) also what is wrong. Without a pod there is no HLS to check."""
    labels = {StreamCheckKind.OWN: own_label, StreamCheckKind.HLS: _("Radio Creștin (HLS)")}
    rows = []
    for kind, check in show.stream_checks(station).items():
        if check.since:
            hint = format_html('{} {}', _("Since"), time_html(check.since))
        elif check.checked_at:
            hint = format_html('{} {}', _("Checked"), show.ago(check.checked_at))
        else:
            hint = ''
        if problems and check.problem and check.key == show.DOWN:
            hint = format_html('{}. {}', check.problem, hint)
        rows.append(Row(labels[kind], pill(show.UPTIME_LABELS[check.key], STREAM_WORDS[check.key]), hint=hint))
    return rows


def partner_public_details(station):
    """A partner's "Public details": every field its pencil changes (partners forms.STATION_SECTIONS['public']), as
    listeners see them, "—" for none; the description last, folded."""
    owner = station.owner
    rows = [Row(_("Station's name"), station.title), Row(_("Website"), external(station.website))]
    for label, own, owners in ((_("Email"), station.email, getattr(owner, 'public_email', '')),
                               (_("Public phone"), station.phone, getattr(owner, 'phone', '')),
                               (_("WhatsApp"), station.whatsapp, getattr(owner, 'whatsapp', ''))):
        value, hint = with_owners(own, owners, _("From your public contacts: the station has none of its own"))
        rows.append(Row(label, value, hint=hint, copy=value or ''))
    page = station.facebook_page_id
    link, text = station.description_link, station.description_action_title
    logo = station.thumbnail_url or (station.thumbnail.url if station.thumbnail else '')
    rows += [
        Row(_("Facebook page"), external(f'https://www.facebook.com/{page}', page) if page else None),
        Row(_("Description button"), external(link, text or link) if link else text or None),
        Row(_("RSS feed"), external(station.rss_feed)),
        Row(_("Logo"), external(logo, _("View the logo")) if logo else None),
    ]
    if not station.description:
        rows.append(Row(_("Description"), None))
    return Section('public', PUBLIC_DETAILS, rows, description=station.description or '')


def partner_listening(station, player_base, edit=''):
    rows = [Row(_("Stream URL"), external(station.stream_url), copy=station.stream_url),
            *stream_check_rows(station, _("Your stream"))]
    if station.has_live_pod:
        rows.append(Row(_("Player"), external(f'{player_base}/{station.slug}/')))
    return Section('listening', LISTENING, rows, edit=edit)


def partner_reviews(station, reviews_url):
    rows = rating_rows(station)
    if not rows:
        return Section('reviews', REVIEWS, [], empty=_("Reviews appear here when listeners rate the station."))
    return Section('reviews', REVIEWS, rows, links=[Link(_("View reviews"), reviews_url)] if reviews_url else [])


def partner_statistics(stats_url):
    return Section('statistics', STATISTICS, [], links=[Link(_("View statistics"), stats_url)] if stats_url else [],
                   empty=_("Listeners, listening hours and the songs played, by day."))


class PartnerStationPage:
    """A partner's station record page in sections (for partners.PartnerStationAdmin, before its PartnerModelAdmin):
    the header strip (listeners, the song playing), then Public details, Listening, Reviews and Statistics. Each
    section shows every field it holds and its pencil opens only them, in a dialog (`partner_section_url(request,
    obj, key)`; no whole form, the user 2026-12-12); the rail keeps the notes only. The admin gives
    `partner_reviews_url` and `partner_stats_url` too."""

    change_form_before_template = SECTIONS_TEMPLATE
    player_base = 'https://live.radiocrestin.ro'

    def partner_section_url(self, request, obj, key):
        """One section's fields ('public', 'listening') as a dialog's form; '' while the admin has none."""
        return ''

    def partner_section_rows(self, request, obj, key):
        """That dialog's form's skeleton while it loads (admin_portal containers.skeleton)."""
        return ''

    def partner_reviews_url(self, request, obj):
        return ''

    def partner_stats_url(self, request, obj):
        return ''

    def get_ui_detail_title(self, request, obj):
        return title(obj)

    def get_ui_key_facts(self, request, obj):
        return key_facts(self, request, obj)

    def ui_record_context(self, request, obj, context):
        found = super().ui_record_context(request, obj, context)
        public, listening = partner_public_details(obj), partner_listening(obj, self.player_base)
        for section in (public, listening):
            section.edit = self.partner_section_url(request, obj, section.key)
            section.edit_rows = self.partner_section_rows(request, obj, section.key)
        found.update(title=tab_title(self), ui_station_sections=[
            public, listening,
            partner_reviews(obj, self.partner_reviews_url(request, obj)),
            partner_statistics(self.partner_stats_url(request, obj)),
        ], ui_main_modules=[], ui_rail_modules=[], ui_details_rows=[], ui_details_edit='', ui_table_modules=[])
        return found

