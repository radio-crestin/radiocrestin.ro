"""A station's page read at a glance: its sections, in the order staff look for things, and the header's facts.

The header says what the station is doing now: its state and since when (the badge), its type, its listeners and the
song playing. Then one section per question, each a module with a list of labels and values and its own pencil (that
section's fields in the drawer), its tables right under it:

    Listening        the stream, live transcoding, the HLS playlists and the player, the volume, the uptime check's
                     latency and problem; the streams (and a playlist station's API and items)
    Public details   what listeners see: site, contacts (else the owner's), Facebook, description, posts, logo
    Owner            who owns it, the agreement and what waits for review, the update link
    Metadata         how songs are detected and when the last report came; the scrapers and the history
    Platforms        visibility, where it shows and where it is hidden, its order; the groups
    Reviews          the rating, how many, the newest
    Technical        IDs and versions, folded

Nothing is said twice: the header's state, song and listeners aren't rows below. `station_sections` builds them for
the station's admin (stations.py); `stations/sections.html` draws them.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from django.db.models import Avg, Count
from django.urls import NoReverseMatch, reverse
from django.utils.formats import number_format
from django.utils.html import format_html, format_html_join
from django.utils.text import Truncator
from django.utils.translation import gettext_lazy as _, ngettext

from superapp.apps.admin_portal.templatetags.ui import icon, pill, when
from superapp.apps.admin_portal.ui import record
from superapp.apps.admin_portal.ui.pages import DetailRow
from superapp.apps.admin_portal.ui.record import time_html
from superapp.apps.admin_portal.ui.record_actions import edit_url

from ..forms.platform_choices import platforms_in_words
from ..models import Agreement, MetadataTimestampSource, Platform, Reviews, StationKind
from ..services import station_health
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
    edit: str = ''  # the pencil: this section's fields in the drawer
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


def stars(value):
    """★ 4.6: a rating out of 5, one decimal."""
    return format_html('{} {}', icon('star', size=14), number_format(round(value, 1), decimal_pos=1))


def with_owners(own, owners):
    """The station's own contact, else its owner's (said under it), else none."""
    if own:
        return own, ''
    if owners:
        return owners, _("The owner's: the station has none of its own")
    return None, ''


# The header ----------------------------------------------------------------------------------------------------------

def status_badge(station):
    """(tone, words): the list's status, and since when it holds where that is known ("Live for 3 h", "Not reporting
    for 2 h", "Down for 45 min")."""
    key, words = show.station_status(station)
    uptime = station.latest_station_uptime
    lasted = ''
    if uptime is not None and key == show.LIVE:
        lasted = station_health.lasted(show.state_since(uptime))
    elif uptime is not None and key == show.NOT_REPORTING:
        lasted = station_health.lasted(uptime.timestamp)
    if lasted:
        words = _("%(status)s for %(lasted)s") % {'status': words, 'lasted': lasted}
    return show.STATION_STATUS_LABELS[key], words


def now_playing_of(station):
    now_playing = station.latest_station_now_playing
    if now_playing is not None and now_playing.station_id == station.pk:
        now_playing.station = station  # its status reads the station: no query
    return now_playing


def key_facts(model_admin, request, station):
    """The strip under the header: who listens now and what plays (with how fresh it is)."""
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
    url = record.related_link(model_admin, request, now_playing) if now_playing is not None else ''
    return [
        DetailRow(_("Listeners now"), number_format(listeners, force_grouping=True) if listeners is not None else None),
        DetailRow(_("Now playing"), playing, href=url),
        DetailRow(_("Started"), started),
    ]


# The sections --------------------------------------------------------------------------------------------------------

def pencil(model_admin, request, station, fieldset):
    if not model_admin.has_change_permission(request, station):
        return ''
    return edit_url(model_admin, station, record.fieldset_slug(fieldset))


def listening(model_admin, request, station, streaming_base, player_base, playlist_api, curl):
    rows = [Row(_("Stream URL"), external(station.stream_url), copy=station.stream_url)]
    if station.transcode_enabled:
        base = f'{streaming_base}/{station.slug}'
        playlists = [(_("AAC+"), f'{base}/aac/index.m3u8'), (_("Master"), f'{base}/master.m3u8'),
                     (_("Compatible"), f'{base}/index.m3u8')]
        rows += [
            Row(_("Live transcoding"), _("On")),
            Row(_("HLS playlists"), format_html_join('', '<div>{}: {}</div>',
                                                     ((label, external(url)) for label, url in playlists))),
            Row(_("Player"), external(f'{player_base}/{station.slug}/')),
        ]
    else:
        rows.append(Row(_("Live transcoding"), _("Off"), hint=_("No HLS playlists and no player.")))
    rows.append(Row(_("Audio gain"), f'{station.audio_gain_db:+g} dB'.replace('-', '−') if station.audio_gain_db
                    else '0 dB'))
    uptime = station.latest_station_uptime
    if not station.check_uptime:
        rows.append(Row(_("Uptime checks"), _("Off: nothing checks the stream")))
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
    links = []
    uptime_url = record.related_link(model_admin, request, uptime) if uptime is not None else ''
    if uptime_url:
        links.append(Link(_("View the uptime check"), uptime_url))
    if station.station_type == StationKind.PLAYLIST:
        rows += playlist_rows(station, playlist_api, curl)
    return Section('listening', LISTENING, rows, edit=pencil(model_admin, request, station, LISTENING), links=links)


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


def public_details(model_admin, request, station):
    owner = station.owner
    rows = [Row(_("Website"), external(station.website))]
    for label, own, owners in (
        (_("Email"), station.email, getattr(owner, 'public_email', '')),
        (_("Public phone"), station.phone, getattr(owner, 'phone', '')),
        (_("WhatsApp"), station.whatsapp, getattr(owner, 'whatsapp', '')),
    ):
        value, hint = with_owners(own, owners)
        rows.append(Row(label, value, hint=hint, copy=value or ''))
    page = station.facebook_page_id
    rows.append(Row(_("Facebook page"), external(f'https://www.facebook.com/{page}', page) if page else None))
    if station.description_link:
        rows.append(Row(_("Description button"), external(station.description_link,
                                                          station.description_action_title or station.description_link)))
    if station.rss_feed:
        rows.append(Row(_("RSS feed"), external(station.rss_feed),
                        hint=_("Its latest post is featured.") if station.feature_latest_post else ''))
    logo = station.thumbnail.url if station.thumbnail else station.thumbnail_url
    rows.append(Row(_("Logo"), external(logo, _("View the logo")) if logo else None,
                    hint=_("Uploaded") if station.thumbnail else ''))
    return Section('public', PUBLIC_DETAILS, rows, edit=pencil(model_admin, request, station, PUBLIC_DETAILS),
                   description=station.description or '')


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
        rows.append(Row(_("Update link"), update_page))
        answered = Agreement.objects.filter(owner=found).values_list('answered_at', flat=True).first()
        if answered:
            rows.append(Row(_("Answered"), time_html(answered)))
    return Section('owner', OWNER, rows, edit=edit)


def metadata(model_admin, request, station):
    rows = [Row(_("Song changes detected by"), station.get_metadata_timestamp_source_display())]
    if station.metadata_timestamp_source == MetadataTimestampSource.SCRAPER:
        rows.append(Row(_("Scraped every"), seconds(station.metadata_scrape_interval)))
    rows.append(Row(_("Title offset"), seconds(station.id3_metadata_delay_offset),
                    hint=_("Positive: titles arrive late; negative: early.")))
    now_playing = now_playing_of(station)
    links = []
    if now_playing is None:
        rows.append(Row(_("Last report"), None, hint=_("Its scraper or stream sends what plays.")))
    else:
        key, words = show.now_playing_status(now_playing)
        rows.append(Row(_("Last report"), format_html('{} {}', show.ago(now_playing.updated_at),
                                                      pill(show.NOW_PLAYING_LABELS[key], words))))
        raw = now_playing.raw_data if isinstance(now_playing.raw_data, dict) else {}
        if now_playing.song_id is None and raw.get('raw_title'):
            rows.append(Row(_("Title received"), raw['raw_title']))
        if now_playing.error:
            rows.append(Row(_("Error"), format_html('<span class="el-mono whitespace-pre-wrap">{}</span>',
                                                    Truncator(str(now_playing.error)).chars(400))))
        url = record.related_link(model_admin, request, now_playing)
        if url:
            links.append(Link(_("View details"), url))
    return Section('metadata', METADATA, rows, edit=pencil(model_admin, request, station, METADATA), links=links,
                   empty='')


def platforms(model_admin, request, station):
    devices = station.visible_to_devices.count() if not station.is_public else 0
    visibility = _("Public") if station.is_public else ngettext(
        'Private: %(count)d device sees it', 'Private: %(count)d devices see it', devices) % {'count': devices}
    rows = []
    if station.disabled:
        rows.append(Row(_("Disabled"), _("Yes"), hint=_("The apps and the website leave it out.")))
    rows += [
        Row(_("Visibility"), visibility),
        Row(_("Shows on"), platforms_in_words(station.platforms) if station.platforms else
            _("Nowhere: the API leaves it out (hidden everywhere, or the station asked to be removed).")),
    ]
    hidden = [str(label) for key, label in Platform.choices if key in set(station.hidden_platforms or ())]
    if hidden:
        rows.append(Row(_("Hidden on"), ', '.join(hidden)))
    rows.append(Row(_("Order"), show.order(station.station_order), hint=_("Lower comes first in the apps.")))
    return Section('platforms', PLATFORMS, rows, edit=pencil(model_admin, request, station, PLATFORMS))


def reviews(model_admin, request, station):
    found = Reviews.objects.filter(station=station, verified=True).aggregate(count=Count('id'), rating=Avg('stars'))
    if not found['count']:
        return Section('reviews', REVIEWS, [], empty=_("No reviews yet."))
    list_url = reviews_list(model_admin, request, station)
    links = [Link(_("View reviews"), list_url)] if list_url else []
    newest = Reviews.objects.filter(station=station, verified=True).order_by('-created_at').first()
    rows = [
        Row(_("Rating"), stars(found['rating']), hint=_("Out of 5")),
        Row(_("Reviews"), ngettext('%(count)d review', '%(count)d reviews', found['count']) % {'count': found['count']}),
        Row(_("Newest"), format_html('{} {}', stars(newest.stars), when(newest.created_at)),
            hint=Truncator(newest.message or '').chars(160)),
    ]
    return Section('reviews', REVIEWS, rows, links=links)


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
            hint=_("Goes up with each change of its stream or metadata settings: its streaming pod reloads them.")),
        Row(_("Created"), time_html(station.created_at)),
        Row(_("Updated"), time_html(station.updated_at)),
    ]
    return Section('technical', TECHNICAL, rows, edit=pencil(model_admin, request, station, TECHNICAL), folded=True)
