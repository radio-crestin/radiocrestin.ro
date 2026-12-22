"""The addresses the apps play a station from (HLS, proxied, direct), a table on the station's page (Listening): the
type, the URL to copy, the order the apps try them in and whether it works (the station's check, on its main stream).
The list redirects to the station's page (ListOnStationPage). A row opens its form in the drawer; its "…" moves it up
or down the order, edits or deletes it; the "+" adds one with the station filled in."""
from django.contrib import admin
from django.db.models import Q
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.templatetags.ui import icon, pill
from superapp.apps.admin_portal.ui.pages import DetailRow, QuickFilter

from ..management.commands.check_hls_streams import is_pod_hls
from ..models import StationStreams, StreamCheckKind
from ..services import station_order
from . import station_display as show
from .station_order import MovesInStationOrder

ENABLED_LABELS = {True: 'success', False: ''}
# The model's choices are in title case.
TYPE_WORDS = {'HLS': _("HLS"), 'proxied_stream': _("Proxied stream"), 'direct_stream': _("Direct stream")}
# A stream's health: the station's uptime check (UPTIME_LABELS' keys), or one of these.
STREAM_OFF, NO_POD = 'stream_off', 'no_pod'
HEALTH_LABELS = {**show.UPTIME_LABELS, STREAM_OFF: '', NO_POD: 'danger'}


def stream_health(stream):
    """(key, words), or None (a "—") for a stream nothing checks. Two are checked, each apart (show.stream_checks): the
    station's stream URL and our HLS of it; a disabled stream says so, and our HLS for a station without a
    live-streaming pod (transcoding off, private) is a playlist nobody makes (check_hls_streams)."""
    station = stream.station
    if not stream.enabled:
        return STREAM_OFF, _("Disabled")
    if is_pod_hls(stream.stream_url) and not station.has_live_pod:
        return NO_POD, _("No transcoding") if not station.transcode_enabled else _("No pod")
    if is_pod_hls(stream.stream_url):
        kind = StreamCheckKind.HLS
    elif stream.stream_url == station.stream_url:
        kind = StreamCheckKind.OWN
    else:
        return None
    key = show.stream_checks(station)[kind].key
    return key, show.UPTIME_WORDS[key]


def enabled_words(enabled):
    return enabled, _("Enabled") if enabled else _("Disabled")


@admin.register(StationStreams, site=superapp_admin_site)
class StationStreamsAdmin(MovesInStationOrder, show.ListOnStationPage, show.SearchWords, SuperAppModelAdmin):
    row_order = station_order.STREAMS
    moved_words = (_("Moved up: the apps try it sooner."), _("Moved down: the apps try it later."))
    formfield_overrides = show.ONE_LINE_TEXT
    ui_create_description = _("An address the apps play a station from: HLS, proxied or direct")
    ui_parent = 'station'
    ui_add_label = _("Add stream")
    ui_empty_text = _("A station's streams appear here once added from its page.")
    list_display = ['stream_cell', 'station_cell', 'type', 'order_cell', 'enabled_badge', 'created_at']
    default_hidden_columns = ('created_at',)
    ui_status_column = 'enabled_badge'
    list_filter = ['type', 'enabled', 'station', 'created_at']
    search_fields = ['stream_url', 'station__title']
    list_select_related = ['station', 'station__latest_station_uptime']  # its health reads the station's checks
    readonly_fields = ['created_at', 'updated_at']
    ordering = ['station__station_order', 'station__title', *station_order.STREAMS.by]  # the apps' order
    ui_quick_filters = (
        QuickFilter('hls', _("HLS"), q=Q(type='HLS')),
        QuickFilter('proxied', _("Proxied"), q=Q(type='proxied_stream')),
        QuickFilter('direct', _("Direct"), q=Q(type='direct_stream')),
        QuickFilter('disabled', _("Disabled"), q=Q(enabled=False)),
    )
    fieldsets = (
        (_("Stream"), {'fields': ('station', 'stream_url', 'type', 'station_stream_order', 'enabled')}),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related('station__stream_checks')

    def get_form(self, request, obj=None, change=False, **kwargs):
        form = super().get_form(request, obj, change=change, **kwargs)
        if 'station_stream_order' in form.base_fields:
            form.base_fields['station_stream_order'].label = _("Order")
        return form

    ui_search_words = _("URL or station")  # the search box and "No results"

    @display(description=_("Stream URL"), ordering='stream_url')
    def stream_cell(self, obj):
        return obj.stream_url

    @display(description=_("Type"), ordering='type')
    def type_cell(self, obj):
        return TYPE_WORDS.get(obj.type, obj.type)

    @display(description=_("Stream URL"), ordering='stream_url')
    def url_cell(self, obj):
        """The URL in one line (whole on hover) and a copy button over the row's link."""
        return format_html(
            '<span class="el-copy-value relative z-10"><span class="el-mono truncate max-w-xs" title="{}">{}</span>'
            '<button type="button" class="el-copy" data-copy="{}" data-copied="{}" aria-label="{}" data-tip="{}">{}'
            '</button></span>', obj.stream_url, obj.stream_url, obj.stream_url, _("Copied"), _("Copy the stream URL"),
            _("Copy"), icon('clipboard', size=13))

    @display(description=_("Health"))
    def health_cell(self, obj):
        """The health's badge; "—" for a stream nothing checks."""
        found = stream_health(obj)
        return pill(HEALTH_LABELS[found[0]], found[1]) if found else None

    @display(description=_("Station"), ordering='station__title')
    def station_cell(self, obj):
        return show.station_named(obj.station)

    @display(description=_("Order"), ordering='station_stream_order')
    def order_cell(self, obj):
        return show.order(obj.station_stream_order)

    @display(description=_("Status"), ordering='enabled', label=ENABLED_LABELS)
    def enabled_badge(self, obj):
        return enabled_words(obj.enabled)

    def get_ui_detail_title(self, request, obj):
        return TYPE_WORDS.get(obj.type, obj.type)

    def get_ui_detail_facts(self, request, obj):
        return [DetailRow(_("Stream URL"), obj.stream_url, copy=True)]
