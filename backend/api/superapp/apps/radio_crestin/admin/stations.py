"""Stations: the directory staff scan to keep every station streaming and correctly described, and each station's
page.

The list: the logo and name first, one status badge in words (Live, Down, Private, Disabled, Not checked), type,
groups, the song playing and the order; tabs for the questions asked of it (which are down, disabled, private,
playlists, which have stale metadata); the rest behind Filter.

The page: the station's logo, name and status, its slug, type, visibility, owner and order; what it plays now, its
stream (HLS and the player), its metadata timing, its scrapers, streams, playlist items (playlist stations, with
their API key), the songs it played and its groups as tables with "+"; the details, visibility, owner, uptime and
logo in the rail. Its actions follow its state: scrape now (an enabled station), open the player and the HLS
playlist (live transcoding on), the update email (StationUpdateEmailsMixin) and, for a playlist station, a new API
key. Editing opens the whole form as a page: its owner and allowed devices are searched as you type, which needs the
page's scripts.
"""
import json
import os
import secrets
from dataclasses import replace

import unfold.decorators
from django.conf import settings
from django.contrib import admin, messages
from django.db.models import Q
from django.http import HttpResponseNotAllowed, HttpResponseRedirect
from django.shortcuts import redirect
from django.template.loader import render_to_string
from django.template.response import TemplateResponse
from django.urls import reverse, reverse_lazy
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext
from import_export import resources
from unfold.widgets import UnfoldAdminTextInputWidget

from superapp.apps.admin_portal.admin import SuperAppModelAdmin, SuperAppStackedInline, SuperAppTabularInline
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui import record
from superapp.apps.admin_portal.ui.pages import DetailCard, DetailRow, MenuItem, QuickFilter
from superapp.apps.admin_portal.ui.record import time_html
from superapp.apps.admin_portal.ui.record_actions import ObjectAction, edit_url
from superapp.apps.admin_portal.utils.post_actions import shows_own_page

from ..forms.platform_choices import StationPlatformsForm, platforms_in_words
from ..models import (
    StationKind, StationPlaylistItems, Stations, StationsMetadataFetch, StationStreams, StationToStationGroup,
)
from ..services import station_health
from . import station_display as show
from .station_update_emails import StationUpdateEmailsMixin, UpdateEmailFilter
from .stations_metadata_fetch import FORM_LABELS as METADATA_LABELS

# Streaming pod base URL — browser-accessible URL for the HLS streaming pods
# Dev: http://localhost:8085 (docker-compose maps 8085→8080)
# Prod: https://live.radiocrestin.ro
STREAMING_BASE_URL = os.environ.get('STREAMING_BASE_URL', 'http://localhost:8085')
PLAYER_BASE_URL = 'https://live.radiocrestin.ro'
PLAYLIST_API_URL = 'https://api.radiocrestin.ro/api/v1/station-playlist/update'
# Types whose page lists playlist items (a TV station can carry one too).
PLAYLIST_KINDS = (StationKind.PLAYLIST, StationKind.TV)
TEMPLATES = 'admin/radio_crestin/stations'
# What each table's "+" adds, in ui_related's order.
ADVANCED = _("Advanced")
# Text columns that hold one line (a name, an address): a one-line input, not a three-row box.
ONE_LINE_FIELDS = ('title', 'email', 'description_action_title', 'facebook_page_id')
TABLE_ADD_LABELS = (_("Add metadata scraper"), _("Add stream"), _("Add playlist item"), '', _("Add to a group"))


class StationResource(resources.ModelResource):
    class Meta:
        model = Stations
        # The playlist API key is a credential: neither exported nor set by an import ("Regenerate playlist API key").
        exclude = ('latest_station_uptime', 'latest_station_now_playing', 'playlist_api_key')
        import_id_fields = ('id',)


# The edit form's rows (the station's page shows them as tables, ui_related) -----------------------------------------

class StationRowsInline:
    """The station form's rows (its groups, streams, playlist items, scrapers): `form_labels` in sentence case where
    the models say Title Case; a select of another table (a scraper's category, a membership's group) reads its
    choices once for every row, and each row's summary reads its choice from the row's query."""
    shared_choice_fields = ()
    form_labels = {}

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        return queryset.select_related(*self.shared_choice_fields) if self.shared_choice_fields else queryset

    def get_formset(self, request, obj=None, **kwargs):
        formset = super().get_formset(request, obj, **kwargs)
        for name in self.shared_choice_fields:
            field = formset.form.base_fields.get(name)
            if field is not None:
                field.choices = list(field.choices)  # each form's copy keeps the list: no query per row
        show.relabel(formset.form, self.form_labels)
        return formset


class StationToStationGroupInline(StationRowsInline, SuperAppTabularInline):
    model = StationToStationGroup
    fk_name = 'station'
    extra = 0
    fields = ['group', 'station_to_station_group_order']
    shared_choice_fields = ('group',)
    form_labels = {'station_to_station_group_order': _("Order")}
    verbose_name = _("Group")
    verbose_name_plural = _("Groups")
    ui_summary_fields = ('group', 'station_to_station_group_order')


class StationStreamsInline(StationRowsInline, SuperAppTabularInline):
    model = StationStreams
    formfield_overrides = show.ONE_LINE_TEXT_INLINE
    fk_name = 'station'
    extra = 0
    fields = ['stream_url', 'type', 'station_stream_order', 'enabled']
    form_labels = {'station_stream_order': _("Order")}
    verbose_name = _("Stream")
    verbose_name_plural = _("Streams")
    ui_summary_fields = ('stream_url', ('type', 'enabled'))


class StationPlaylistItemsInline(StationRowsInline, SuperAppTabularInline):
    model = StationPlaylistItems
    formfield_overrides = show.ONE_LINE_TEXT_INLINE
    fk_name = 'station'
    extra = 0
    fields = ['type', 'url', 'title', 'thumbnail', 'thumbnail_url', 'playlist_item_order', 'enabled']
    form_labels = {'playlist_item_order': _("Order")}
    verbose_name = _("Playlist item")
    verbose_name_plural = _("Playlist items")
    ui_summary_fields = (('title',), ('type', 'url'))


class StationsMetadataFetchInline(StationRowsInline, SuperAppStackedInline):
    model = StationsMetadataFetch
    formfield_overrides = show.ONE_LINE_TEXT_INLINE
    fk_name = 'station'
    extra = 0
    ordering = ['-priority']
    shared_choice_fields = ('station_metadata_fetch_category',)
    form_labels = METADATA_LABELS
    fields = ['station_metadata_fetch_category', 'url', 'priority', 'dirty_metadata', 'split_character',
              'station_name_regex', 'artist_regex', 'title_regex']
    verbose_name = _("Metadata scraper")
    verbose_name_plural = _("Metadata scrapers")
    ui_summary_fields = ('station_metadata_fetch_category', 'url')


# Sentence-case labels for the model's title-case verbose names (the form and the page's rows).
FIELD_LABELS = {
    'station_type': _("Type"),
    'station_order': _("Order"),
    'is_public': _("Public"),
    'visible_to_devices': _("Visible to devices"),
    'transcode_enabled': _("Live transcoding"),
    'audio_gain_db': _("Audio gain (dB)"),
    'metadata_timestamp_source': _("Song changes come from"),
    'metadata_scrape_interval': _("Scrape every (seconds)"),
    'id3_metadata_delay_offset': _("Title delay (seconds)"),
    'thumbnail_url': _("Logo URL"),
    'thumbnail': _("Logo"),
    'description_action_title': _("Description button"),
    'description_link': _("Description link"),
    'rss_feed': _("RSS feed"),
    'feature_latest_post': _("Feature the latest post"),
    'facebook_page_id': _("Facebook page ID"),
    'check_uptime': _("Check uptime"),
    'latest_station_uptime': _("Latest uptime check"),
    'latest_station_now_playing': _("Latest now playing"),
}


@admin.register(Stations, site=superapp_admin_site)
class StationsAdmin(show.SearchWords, StationUpdateEmailsMixin, SuperAppModelAdmin):
    resource_classes = [StationResource]  # (resource_class is deprecated in django-import-export 4)
    # Unfold's full add page: it fills the slug from the title as you type (prepopulated_fields' script).
    ui_add_dialog = False
    ui_add_label = _("Add station")
    ui_create_description = _("A radio, TV or playlist station the apps play")
    ui_summary = _("Every station the website and the apps play, in their order.")
    ui_empty_text = _("Stations appear here once you add them.")
    form = StationPlatformsForm

    list_display = ['station_cell', 'status_badge', 'type_cell', 'groups_cell', 'now_playing_cell',
                    'order_cell', 'website', 'updated_at']
    default_hidden_columns = ('website', 'updated_at')
    ui_status_column = 'status_badge'
    list_filter = [
        UpdateEmailFilter, 'disabled', 'is_public',
        *(show.titled(Stations, name, FIELD_LABELS[name]) for name in (
            'station_type', 'transcode_enabled', 'check_uptime', 'metadata_timestamp_source', 'feature_latest_post')),
        'groups', 'created_at',
    ]
    list_per_page = 100  # every station (~90) on one page
    search_fields = ['title', 'slug', 'website', 'email']
    ui_quick_filters = (
        QuickFilter('live', _("Live"), q=show.live_q),
        QuickFilter('attention', _("Needs attention"), q=station_health.needs_attention_q),  # the Overview's
        QuickFilter('down', _("Down"), q=show.down_q),
        QuickFilter('stale', _("Stale metadata"), q=show.stale_metadata_q),
        QuickFilter('disabled', _("Disabled"), q=Q(disabled=True)),
        QuickFilter('private', _("Private"), q=Q(is_public=False)),
        QuickFilter('playlists', _("Playlists"), q=Q(station_type=StationKind.PLAYLIST)),
    )
    ui_export_date_field = 'created_at'

    prepopulated_fields = {'slug': ('title',)}
    autocomplete_fields = ['latest_station_uptime', 'latest_station_now_playing', 'visible_to_devices', 'owner']
    readonly_fields = ['platforms_display', 'update_page_display']

    # The page: "Station" is the header and its key facts, the cards (get_ui_cards) draw now playing, the stream
    # and the playlist API; the ui-aside ones are the rail. The form: these as sections, the rare ones collapsed.
    fieldsets = (
        (_("Station"), {
            'fields': ('title', 'slug', 'station_type', 'station_order'),
            'classes': ('ui-form-only',),
        }),
        (_("Streaming"), {
            'fields': ('stream_url', 'transcode_enabled', 'audio_gain_db'),
            'classes': ('ui-form-only',),
        }),
        (_("Metadata"), {
            'fields': ('metadata_timestamp_source', 'metadata_scrape_interval', 'id3_metadata_delay_offset'),
            'description': _("When a new song is detected and how its time is corrected."),
        }),
        (_("Description and posts"), {
            'fields': ('description', 'description_action_title', 'description_link',
                       'rss_feed', 'feature_latest_post', 'facebook_page_id'),
            'classes': ('collapse',),
        }),
        (_("Details"), {
            'fields': ('website', 'email', 'phone', 'whatsapp'),
            'classes': ('ui-aside',),
        }),
        # Grouped together: the allowlist only applies when not public
        (_("Visibility"), {
            'fields': ('disabled', 'is_public', 'visible_to_devices', 'allowed_platforms', 'platforms_display'),
            'classes': ('ui-aside',),
        }),
        (_("Owner"), {
            'fields': ('owner', 'update_page_display'),
            'classes': ('ui-aside',),
        }),
        (_("Logo"), {
            'fields': ('thumbnail', 'thumbnail_url'),
            'classes': ('ui-aside', 'collapse'),
        }),
        (ADVANCED, {
            'fields': ('check_uptime', 'latest_station_uptime', 'latest_station_now_playing'),
            'classes': ('ui-form-only', 'collapse'),
            'description': _("The scrapers keep the latest uptime check and now playing up to date."),
        }),
    )

    inlines = [StationsMetadataFetchInline, StationStreamsInline, StationPlaylistItemsInline, StationToStationGroupInline]
    ui_related = (
        ('station_metadata_fetches', {
            'title': _("Metadata scrapers"),
            'columns': ('category_cell', 'url_cell', 'priority'),
        }),
        ('station_streams', {
            'title': _("Streams"),
            'columns': ('stream_cell', 'type', 'order_cell', 'enabled_badge'),
        }),
        ('playlist_items', {
            'title': _("Playlist items"),
            'columns': ('item_cell', 'type', 'order_cell', 'enabled_badge'),
        }),
        ('now_playing_history', {
            'title': _("History"),
            'columns': ('song_cell', 'started_cell', 'listeners'),
            'add': False,
        }),
        ('station_to_station_groups', {
            'title': _("Groups"),
            'columns': ('group_cell', 'order_cell'),
        }),
    )
    ui_notes = True
    ui_details_shown = 8
    ui_card_templates = {_("Logo"): f'{TEMPLATES}/logo_rows.html'}
    # The record page's modules after its tables (ui_record_context): long text, rarely changed.
    change_form_after_template = f'{TEMPLATES}/after_tables.html'
    AFTER_TABLES = (_("Description and posts"),)

    # Admin actions for manual scraping + playlist API key management
    actions = ['send_update_emails', 'same_owner',
               'scrape_metadata_rss_sync', 'scrape_metadata_rss_async', 'regenerate_playlist_api_key']
    # Detail actions for individual stations
    actions_detail = [
        'scrape_single_station_sync',
        'scrape_single_station_async',
        'update_email',
        'new_playlist_api_key',
    ]
    actions_list = ['rebuild_website']

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            'latest_station_uptime',
            'latest_station_now_playing',
            'latest_station_now_playing__song',
            'latest_station_now_playing__song__artist',
            'owner',
        ).prefetch_related('groups')

    def get_prepopulated_fields(self, request, obj=None):
        # The add page only: Django's script fills an empty slug, and one section's form (a module's pencil,
        # ?_fieldset=) has no slug to fill (Django's AdminForm then fails on the missing field).
        return super().get_prepopulated_fields(request, obj) if obj is None else {}

    def get_form(self, request, obj=None, change=False, **kwargs):
        form = super().get_form(request, obj, change=change, **kwargs)
        for name, label in FIELD_LABELS.items():
            if name in form.base_fields:
                form.base_fields[name].label = label
        for name in ONE_LINE_FIELDS:
            if name in form.base_fields:
                form.base_fields[name].widget = UnfoldAdminTextInputWidget()
        return form

    def get_fieldsets(self, request, obj=None):
        """The station's page leaves out "Advanced" (form only): its latest uptime check and now playing would come
        back in the rail's Details as "Latest Station Uptime" links, next to their own modules."""
        fieldsets = super().get_fieldsets(request, obj)
        if obj is not None and record.wants_record_page(request):
            return [fieldset for fieldset in fieldsets if str(fieldset[0]) != str(ADVANCED)]
        return fieldsets

    def get_inline_instances(self, request, obj=None):
        """The edit form's rows. The station's page shows them as tables of their own lists (ui_related) and needs
        no forms; a station that isn't a playlist or TV has no playlist items to edit."""
        if obj is not None and record.wants_record_page(request):
            return []
        inlines = super().get_inline_instances(request, obj)
        if obj is not None and not self._has_playlist(obj):
            inlines = [inline for inline in inlines if not isinstance(inline, StationPlaylistItemsInline)]
        return inlines

    @staticmethod
    def _has_playlist(station):
        return station.station_type in PLAYLIST_KINDS or station.playlist_items.exists()

    # The list ---------------------------------------------------------------------------------------------------

    ui_search_words = _("name, slug, website or email")  # the search box and "No results"

    @unfold.decorators.display(description=_("Station"), ordering='title')
    def station_cell(self, obj):
        return show.station_named(obj)

    @unfold.decorators.display(description=_("Status"), label=show.STATION_STATUS_LABELS)
    def status_badge(self, obj):
        return show.station_status(obj)

    @unfold.decorators.display(description=_("Type"), ordering='station_type')
    def type_cell(self, obj):
        return obj.get_station_type_display()

    @unfold.decorators.display(description=_("Order"), ordering='station_order')
    def order_cell(self, obj):
        return show.order(obj.station_order)

    @unfold.decorators.display(description=_("Groups"))
    def groups_cell(self, obj):
        return ', '.join(group.name for group in obj.groups.all()) or None

    @unfold.decorators.display(description=_("Now playing"))
    def now_playing_cell(self, obj):
        now_playing = obj.latest_station_now_playing
        return show.song_words(now_playing.song) if now_playing is not None else None

    def get_ui_menu(self, request):
        """The list's "…": rebuild the website now (it rebuilds by itself a couple of minutes after a change)."""
        if not self.has_change_permission(request):
            return []
        url = reverse('admin:radio_crestin_stations_rebuild_website')
        return [MenuItem(_("Rebuild website now"), href=url, icon="refresh")]

    # The page ---------------------------------------------------------------------------------------------------

    def get_ui_detail_title(self, request, obj):
        return show.named(show.station_logo(obj), obj.title, size=32) if obj.thumbnail_url else obj.title

    def get_ui_detail_facts(self, request, obj):
        return [DetailRow(_("Slug"), obj.slug, mono=True, copy=True)]

    def get_ui_key_facts(self, request, obj):
        owner_url = record.related_link(self, request, obj.owner) if obj.owner_id else ''
        return [
            DetailRow(_("Type"), obj.get_station_type_display()),
            DetailRow(_("Visibility"), _("Public") if obj.is_public else _("Private")),
            DetailRow(_("Owner"), str(obj.owner) if obj.owner_id else None, href=owner_url),
            DetailRow(_("Order"), show.order(obj.station_order)),
        ]

    def get_ui_details(self, request, obj):
        edit = lambda name: self.ui_field_edit_url(request, obj, name)  # noqa: E731
        return [
            DetailRow(_("ID"), str(obj.pk), mono=True, copy=True),
            DetailRow(_("Website"), obj.website or None, href=obj.website or '', edit=edit('website')),
            DetailRow(_("Email"), obj.email or None, copy=bool(obj.email), edit=edit('email')),
            DetailRow(_("Public phone"), obj.phone or None, edit=edit('phone')),
            DetailRow(_("WhatsApp"), obj.whatsapp or None, edit=edit('whatsapp')),
            DetailRow(_("Config version"), obj.config_version,
                      hint=_("Goes up with each change of its stream or metadata settings: its streaming pod "
                             "reloads them.")),
            DetailRow(_("Created"), time_html(obj.created_at)),
            DetailRow(_("Updated"), time_html(obj.updated_at)),
        ]

    def get_ui_cards(self, request, obj):
        """Now playing (a playlist station: its API instead) and the stream before "Metadata"; the uptime in the
        rail."""
        can_change = self.has_change_permission(request, obj)
        first = self._playlist_api_card(request, obj, can_change) if obj.station_type == StationKind.PLAYLIST \
            else self._now_playing_card(request, obj)
        return [
            DetailCard(first, before=_("Metadata")),
            DetailCard(self._streaming_card(request, obj, can_change), before=_("Metadata")),
            DetailCard(self._uptime_card(request, obj), aside=True),
        ]

    def ui_record_context(self, request, obj, context):
        """A station without playlist items to show leaves that table out; a playlist station shows it first. The
        description comes after the tables (after_tables.html). The "+" buttons say what they add."""
        found = super().ui_record_context(request, obj, context)
        after = [str(title) for title in self.AFTER_TABLES]
        found['ui_after_modules'] = [module for module in found['ui_main_modules'] if str(module.title) in after]
        found['ui_main_modules'] = [module for module in found['ui_main_modules'] if str(module.title) not in after]
        tables = found['ui_table_modules']
        add_labels = {f'related-{index}': label for index, label in enumerate(TABLE_ADD_LABELS, start=1)}
        for module in tables:
            module.add_label = add_labels.get(module.key, module.add_label)
        playlist_key = f"related-{[entry[0] for entry in self.ui_related].index('playlist_items') + 1}"
        playlist = [module for module in tables if module.key == playlist_key]
        others = [module for module in tables if module not in playlist]
        if obj.station_type in PLAYLIST_KINDS:
            found['ui_table_modules'] = playlist + others
        else:
            found['ui_table_modules'] = others + [module for module in playlist if module.rows]
        return found

    def _now_playing_card(self, request, obj):
        now_playing = obj.latest_station_now_playing
        song = now_playing.song if now_playing is not None else None
        status = show.now_playing_status(now_playing) if now_playing is not None else None
        url = ''
        if now_playing is not None:
            url = record.related_link(self, request, now_playing)
        raw_title = (now_playing.raw_data or {}).get('raw_title', '') if now_playing is not None and \
            isinstance(now_playing.raw_data, dict) else ''
        return render_to_string(f'{TEMPLATES}/now_playing_card.html', {
            'now_playing': now_playing,
            'song': song,
            'song_title': song.name if song else '',
            'artist': song.artist.name if song and song.artist_id else '',
            'cover': show.song_cover(song, now_playing),
            'status': status,
            'tone': show.NOW_PLAYING_LABELS[status[0]] if status else '',
            'started': show.ago(now_playing.timestamp) if now_playing else None,
            'reported': show.ago(now_playing.updated_at) if now_playing else None,
            'raw_title': raw_title if not song else '',
            'error': json.dumps(now_playing.error, indent=2, ensure_ascii=False)[:2000] if now_playing is not None
            and now_playing.error else '',
            'url': url,
        }, request=request)

    def _streaming_card(self, request, obj, can_change):
        base = f"{STREAMING_BASE_URL}/{obj.slug}"
        hls = [
            (_("AAC+"), f"{base}/aac/index.m3u8"),
            (_("Master"), f"{base}/master.m3u8"),
            (_("Compatible"), f"{base}/index.m3u8"),
        ] if obj.transcode_enabled else []
        return render_to_string(f'{TEMPLATES}/streaming_card.html', {
            'station': obj,
            'gain': f'{obj.audio_gain_db:+g} dB' if obj.audio_gain_db else '0 dB',
            'hls': hls,
            'player': self._player_url(obj) if obj.transcode_enabled else '',
            'edit': edit_url(self, obj, record.fieldset_slug(_("Streaming"))) if can_change else '',
        }, request=request)

    def _playlist_api_card(self, request, obj, can_change):
        return render_to_string(f'{TEMPLATES}/playlist_api_card.html', {
            'station': obj,
            'endpoint': PLAYLIST_API_URL,
            'curl': self._playlist_curl(obj) if obj.playlist_api_key else '',
            'new_key': self._action_url('new_playlist_api_key', obj) if can_change else '',
        }, request=request)

    def _uptime_card(self, request, obj):
        uptime = obj.latest_station_uptime
        status = None
        if uptime is not None:
            uptime.station = obj  # uptime_status reads it: no query
            status = show.uptime_status(uptime)
        return render_to_string(f'{TEMPLATES}/uptime_card.html', {
            'station': obj,
            'uptime': uptime,
            'status': status,
            'tone': show.UPTIME_LABELS[status[0]] if status else '',
            'latency': show.latency(uptime),
            'checked': show.ago(uptime.timestamp) if uptime is not None else None,
            'since': show.state_since(uptime) if uptime is not None else None,
            'lasted': station_health.lasted(uptime.status_since) if uptime is not None else '',
            'checked_by': show.uptime_checked_by(uptime) if uptime is not None else '',
            'problem': show.uptime_problem(uptime) if uptime is not None else '',
            'url': record.related_link(self, request, uptime) if uptime is not None else '',
        }, request=request)

    @staticmethod
    def _player_url(obj):
        return f"{PLAYER_BASE_URL}/{obj.slug}/"

    @staticmethod
    def _playlist_curl(obj):
        return (
            f"curl -X POST {PLAYLIST_API_URL}"
            f" -H 'X-Api-Key: {obj.playlist_api_key}'"
            " -H 'Content-Type: application/json'"
            " -d '{\"station_slug\": \"" + obj.slug + "\", "
            "\"items\": [{\"type\": \"audio\", \"url\": \"https://example.com/song.mp3\", \"title\": \"Song\"}]}'"
        )

    def _action_url(self, name, obj):
        return reverse(f'{self.admin_site.name}:radio_crestin_stations_{name}', args=(obj.pk,))

    def get_object_actions(self, request, obj):
        """Edit, "Scrape now" (an enabled station) and "Open player" (live transcoding on) as buttons; the update
        email, a scrape in the background, the HLS playlist, a new playlist API key, history and delete in the
        menu."""
        found = super().get_object_actions(request, obj)
        by_url = {action.url.split('?')[0].rstrip('/').rsplit('/', 1)[-1]: action for action in found if action.url}
        scrape = by_url.pop('scrape_single_station_sync', None)
        background = by_url.pop('scrape_single_station_async', None)
        new_key = by_url.pop('new_playlist_api_key', None)
        kept = [self._sentence_case(action) for action in found if action not in (scrape, background, new_key)]
        edit = [action for action in kept if action.shortcut == 'E']
        rest = [action for action in kept if action not in edit]

        actions = list(edit)
        if scrape is not None:
            reason = _("The station is disabled.") if obj.disabled else None
            actions.append(ObjectAction(_("Scrape now"), scrape.url, container='post', icon='refresh',
                                        disabled_reason=reason,
                                        description=_("Checks its uptime and scrapes its metadata and RSS feed.")))
        if obj.transcode_enabled:
            external = {'target': '_blank', 'rel': 'noopener noreferrer'}
            actions.append(ObjectAction(_("Open player"), self._player_url(obj), icon='play', attrs=external))
            actions.append(ObjectAction(_("Open HLS playlist"), f"{STREAMING_BASE_URL}/{obj.slug}/master.m3u8",
                                        icon='external', group=_("Stream"), attrs=external))
        if background is not None and not obj.disabled:
            actions.append(ObjectAction(_("Scrape in the background"), background.url, container='post',
                                        icon='refresh', group=_("Stream")))
        if new_key is not None and obj.station_type == StationKind.PLAYLIST:
            actions.append(ObjectAction(_("New playlist API key"), new_key.url, icon='key', group=_("Playlist API"),
                                        description=_("The current key stops working at once.")))
        return actions + rest

    @staticmethod
    def _sentence_case(action):
        """"Edit station", "Delete station": the theme names them after the model's title-case verbose name."""
        name = str(Stations._meta.verbose_name)
        label = str(action.label)
        return replace(action, label=label.replace(name, name.lower())) if label.endswith(f' {name}') else action

    # Read-only rows ---------------------------------------------------------------------------------------------

    @admin.display(description=_("Shows on"))
    def platforms_display(self, obj):
        """Where the station shows now: "Hidden on", its agreement and the Station Platform Settings."""
        if obj is None or obj.pk is None:  # station 0 is a station
            return '-'
        if not obj.platforms:
            return _("Nowhere: the API leaves it out (hidden everywhere, or the station asked to be removed).")
        return platforms_in_words(obj.platforms)

    # Actions ----------------------------------------------------------------------------------------------------

    def regenerate_playlist_api_key(self, request, queryset):
        """Rotate the playlist update API key on selected playlist stations."""
        regenerated = 0
        for station in queryset.filter(station_type=StationKind.PLAYLIST):
            station.playlist_api_key = secrets.token_urlsafe(32)
            station.save(update_fields=['playlist_api_key'])
            regenerated += 1
        skipped = queryset.count() - regenerated

        if regenerated:
            messages.success(request, ngettext(
                "New playlist API key for %(count)d station: its old key stopped working at once.",
                "New playlist API keys for %(count)d stations: their old keys stopped working at once.",
                regenerated) % {'count': regenerated})
        if skipped:
            messages.warning(request, ngettext(
                "Skipped %(count)d station that isn't a playlist.", "Skipped %(count)d stations that aren't playlists.",
                skipped) % {'count': skipped})
    regenerate_playlist_api_key.short_description = _("Regenerate playlist API key")

    # Asks to confirm on GET (utils/post_actions.py), acts on the POST.
    @unfold.decorators.action(description=_("New playlist API key"), permissions=['change'])
    def new_playlist_api_key(self, request, object_id):
        """A new key for one playlist station, from its page: the old one stops working at once."""
        page = reverse('admin:radio_crestin_stations_change', args=(object_id,))
        station = self.get_object(request, object_id)
        if station is None or station.station_type != StationKind.PLAYLIST:
            messages.error(request, _("Only playlist stations have a playlist API key."))
            return redirect(page)
        station.playlist_api_key = secrets.token_urlsafe(32)
        station.save(update_fields=['playlist_api_key'])
        messages.success(request, _("New playlist API key made"))
        return redirect(page)

    @shows_own_page  # its GET asks to confirm (confirm_action.html); only the POST rebuilds
    @unfold.decorators.action(description=_("Rebuild website now"), permissions=['change'])
    def rebuild_website(self, request):
        """Calls the website's deploy hook right away (changes also rebuild it on their own)."""
        from ..services import web_deploy
        from ..tasks.trigger_web_deploy import trigger_web_deploy

        changelist_url = reverse('admin:radio_crestin_stations_changelist')
        if not web_deploy.hook_url():
            messages.error(request, _('The website rebuild is not configured (WEB_DEPLOY_HOOK_URL is not set).'))
            return redirect(changelist_url)
        if request.method == 'GET':
            return TemplateResponse(request, 'admin/radio_crestin/confirm_action.html', {
                **self.admin_site.each_context(request),
                'opts': self.model._meta,
                'title': _('Rebuild website now'),
                'lines': [_('radiocrestin.ro is rebuilt with the current stations and announcements. '
                            'It also rebuilds on its own a couple of minutes after a change.')],
                'confirm_label': _('Rebuild'),
                'cancel_url': changelist_url,
            })
        if request.method != 'POST':
            return HttpResponseNotAllowed(['GET', 'POST'])
        trigger_web_deploy.delay(force=True)
        messages.success(request, _('The website rebuild has started; it is live in a few minutes.'))
        return redirect(changelist_url)

    def _execute_station_tasks(self, station_id, sync=True):
        from superapp.apps.radio_crestin_scraping.tasks.scrape_station_metadata import scrape_station_metadata
        from superapp.apps.radio_crestin_scraping.tasks.scrape_station_rss_feed import scrape_station_rss_feed
        from superapp.apps.radio_crestin_scraping.tasks.uptime_tasks import check_station_uptime

        if sync:
            results = {
                'uptime': check_station_uptime.apply(args=[station_id]),
                'metadata': scrape_station_metadata.apply(args=[station_id]),
                'rss': scrape_station_rss_feed.apply(args=[station_id])
            }
            return {task: result.get() for task, result in results.items()}
        else:
            return {
                'uptime': check_station_uptime.delay(station_id),
                'metadata': scrape_station_metadata.delay(station_id),
                'rss': scrape_station_rss_feed.delay(station_id)
            }

    def _execute_sync_station_tasks_return_results(self, request, station_id):
        successes = []
        errors = []

        try:
            try:
                station = Stations.objects.get(id=station_id)
                if station.disabled:
                    successes.append(_("%(station)s is disabled: nothing to collect.") % {'station': station.title})
                    return successes, errors
            except Stations.DoesNotExist:
                errors.append(_("Station %(id)s not found.") % {'id': station_id})
                return successes, errors

            task_results = self._execute_station_tasks(station_id, sync=True)

            uptime_data = task_results.get('uptime', {})
            if uptime_data.get('success'):
                status = _("up") if uptime_data.get('is_up') else _("down")
                successes.append(_("Uptime: %(status)s (%(latency)s ms)") % {
                    'status': status, 'latency': uptime_data.get('latency_ms', 0)})
            else:
                errors.append(_("The uptime check failed: %(error)s") % {
                    'error': uptime_data.get('error') or _("unknown error")})

            if station.rss_feed:
                rss_data = task_results.get('rss', {})
                if rss_data.get('success'):
                    count = rss_data.get('posts_count', 0)
                    successes.append(ngettext("RSS feed: %(count)d post", "RSS feed: %(count)d posts", count) % {
                        'count': count})
                else:
                    errors.append(_("The RSS feed failed: %(error)s") % {
                        'error': rss_data.get('error') or _("unknown error")})

            metadata_data = task_results.get('metadata', {})
            if metadata_data.get('success'):
                count = metadata_data.get('scraped_count', 0)
                successes.append(ngettext("Metadata: %(count)d source", "Metadata: %(count)d sources", count) % {
                    'count': count})

            if metadata_data.get('errors'):
                for error in metadata_data['errors']:
                    errors.append(_("Metadata: %(error)s") % {'error': error})

        except ImportError:
            errors.append(str(_("Scraping tasks are not available. Make sure radio_crestin_scraping app is installed.")))
            if settings.DEBUG:
                raise
        except Exception as e:
            errors.append(_("Unexpected error for station %(id)s: %(error)s") % {'id': station_id, 'error': e})
            if settings.DEBUG:
                raise

        return successes, errors

    def scrape_metadata_rss_sync(self, request, queryset):
        total_stations = queryset.count()
        processed_stations = 0
        all_successes = []
        all_errors = []

        for station in queryset:
            processed_stations += 1
            station_successes, station_errors = self._execute_sync_station_tasks_return_results(request, station.id)
            all_successes.extend(station_successes)
            all_errors.extend(station_errors)

        if all_successes:
            messages.success(request, ngettext(
                "Collected %(count)d station: %(tasks)d tasks done.", "Collected %(count)d stations: %(tasks)d tasks done.",
                processed_stations) % {'count': processed_stations, 'tasks': len(all_successes)})
        if all_errors:
            messages.error(request, ngettext(
                "%(count)d error, across %(stations)d stations.", "%(count)d errors, across %(stations)d stations.",
                len(all_errors)) % {'count': len(all_errors), 'stations': processed_stations})

        return HttpResponseRedirect(request.get_full_path())
    scrape_metadata_rss_sync.short_description = _("Scrape metadata, RSS feeds & check uptime (sync)")

    def scrape_metadata_rss_async(self, request, queryset):
        total_stations = queryset.count()
        station_ids = list(queryset.values_list('id', flat=True))

        try:
            all_tasks = []
            for station_id in station_ids:
                station_tasks = self._execute_station_tasks(station_id, sync=False)
                all_tasks.extend(station_tasks.values())

            total_tasks = len(all_tasks)
            messages.success(request, ngettext(
                "Started collecting %(count)d station in the background: its uptime, metadata and RSS feed (%(tasks)d tasks).",
                "Started collecting %(count)d stations in the background: their uptime, metadata and RSS feed (%(tasks)d tasks).",
                total_stations) % {'count': total_stations, 'tasks': total_tasks})
        except ImportError:
            messages.error(request, _("Scraping tasks are not available. Make sure radio_crestin_scraping app is installed."))
        except Exception as e:
            if settings.DEBUG:
                raise
            messages.error(request, _("The background tasks didn't start: %(error)s") % {'error': e})

        return HttpResponseRedirect(request.get_full_path())
    scrape_metadata_rss_async.short_description = _("Scrape metadata, RSS feeds & check uptime (async)")

    @unfold.decorators.action(description=_("Scrape metadata, RSS & check uptime (sync)"))
    def scrape_single_station_sync(self, request, object_id: int):
        try:
            station = Stations.objects.get(pk=object_id)
            if station.disabled:
                messages.success(request, _("%(station)s is disabled: nothing to collect.") % {'station': station.title})
                return redirect(reverse_lazy("admin:radio_crestin_stations_change", args=(object_id,)))
        except Stations.DoesNotExist:
            messages.error(request, _("Station not found."))
            return redirect(reverse_lazy("admin:radio_crestin_stations_change", args=(object_id,)))
        except Exception as e:
            messages.error(request, _("The station didn't load: %(error)s") % {'error': e})
            return redirect(reverse_lazy("admin:radio_crestin_stations_change", args=(object_id,)))

        station_successes, station_errors = self._execute_sync_station_tasks_return_results(request, station.id)

        if station_successes:
            messages.success(request, _("Collected %(station)s: %(results)s.") % {
                'station': station.title, 'results': "; ".join(map(str, station_successes))})
        if station_errors:
            messages.error(request, _("Errors for %(station)s: %(errors)s") % {
                'station': station.title, 'errors': "; ".join(map(str, station_errors))})

        return redirect(reverse_lazy("admin:radio_crestin_stations_change", args=(object_id,)))

    @unfold.decorators.action(description=_("Scrape metadata, RSS & check uptime (async)"))
    def scrape_single_station_async(self, request, object_id: int):
        try:
            station = Stations.objects.get(pk=object_id)
            if station.disabled:
                messages.success(request, _("%(station)s is disabled: nothing to collect.") % {'station': station.title})
                return redirect(reverse_lazy("admin:radio_crestin_stations_change", args=(object_id,)))
        except Stations.DoesNotExist:
            messages.error(request, _("Station not found."))
            return redirect(reverse_lazy("admin:radio_crestin_stations_change", args=(object_id,)))
        except Exception as e:
            messages.error(request, _("The station didn't load: %(error)s") % {'error': e})
            return redirect(reverse_lazy("admin:radio_crestin_stations_change", args=(object_id,)))

        try:
            station_tasks = self._execute_station_tasks(station.id, sync=False)
            total_tasks = len(station_tasks)

            messages.success(request, _(
                "Started collecting %(station)s in the background: its uptime, metadata and RSS feed (%(tasks)d tasks)."
            ) % {'station': station.title, 'tasks': total_tasks})
        except ImportError:
            messages.error(request, _("Scraping tasks are not available. Make sure radio_crestin_scraping app is installed."))
        except Exception as e:
            if settings.DEBUG:
                raise
            messages.error(request, _("The background tasks for %(station)s didn't start: %(error)s") % {
                'station': station.title, 'error': e})

        return redirect(reverse_lazy("admin:radio_crestin_stations_change", args=(object_id,)))
