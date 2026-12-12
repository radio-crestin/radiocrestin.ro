"""The addresses the apps play a station from (HLS, proxied, direct), a table on the station's page (Listening): the
type, the URL to copy, the order the apps try them in and whether each works. The list redirects to the station's page
(ListOnStationPage). A row opens its form in the drawer; its "…" moves it up or down the order, edits or deletes it;
the "+" adds one with the station filled in."""
from django.contrib import admin, messages
from django.db.models import Q
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from unfold.decorators import action, display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.templatetags.ui import icon
from superapp.apps.admin_portal.ui.pages import DetailRow, QuickFilter

from ..management.commands.check_hls_streams import TRANSCODED_HLS_PREFIX
from ..models import StationStreams
from ..services import station_streams
from . import station_display as show

ENABLED_LABELS = {True: 'success', False: ''}
# The model's choices are in title case.
TYPE_WORDS = {'HLS': _("HLS"), 'proxied_stream': _("Proxied stream"), 'direct_stream': _("Direct stream")}
# A stream's health: the station's uptime check (UPTIME_LABELS' keys), or one of these.
STREAM_OFF, NO_TRANSCODING = 'stream_off', 'no_transcoding'
HEALTH_LABELS = {**show.UPTIME_LABELS, STREAM_OFF: '', NO_TRANSCODING: 'danger'}


def stream_health(stream):
    """(key, words): off when disabled; our HLS for a station we don't transcode is a playlist nobody makes; the
    station's uptime check for the stream it checks (the station's stream URL), and for our HLS when its streaming
    pod reported; any other stream is not checked."""
    station = stream.station
    ours = stream.stream_url.startswith(TRANSCODED_HLS_PREFIX)
    if not stream.enabled:
        return STREAM_OFF, _("Disabled")
    if ours and not station.transcode_enabled:
        return NO_TRANSCODING, _("No transcoding")
    uptime = station.latest_station_uptime
    if uptime is not None:
        uptime.station = station  # no query
    checked = stream.stream_url == station.stream_url or (ours and uptime is not None and show.pod_reported(uptime))
    if uptime is None or not checked:
        return show.NOT_CHECKED, show.UPTIME_WORDS[show.NOT_CHECKED]
    return show.uptime_status(uptime)


def enabled_words(enabled):
    return enabled, _("Enabled") if enabled else _("Disabled")


@admin.register(StationStreams, site=superapp_admin_site)
class StationStreamsAdmin(show.ListOnStationPage, show.SearchWords, SuperAppModelAdmin):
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
    list_select_related = ['station', 'station__latest_station_uptime']  # its health reads the station's check
    readonly_fields = ['created_at', 'updated_at']
    ordering = ['station__station_order', 'station__title', *station_streams.ORDER]  # the apps' order
    actions_detail = [{'title': _("Order"), 'items': ['move_up', 'move_down']}]
    ui_quick_filters = (
        QuickFilter('hls', _("HLS"), q=Q(type='HLS')),
        QuickFilter('proxied', _("Proxied"), q=Q(type='proxied_stream')),
        QuickFilter('direct', _("Direct"), q=Q(type='direct_stream')),
        QuickFilter('disabled', _("Disabled"), q=Q(enabled=False)),
    )
    fieldsets = (
        (_("Stream"), {'fields': ('station', 'stream_url', 'type', 'station_stream_order', 'enabled')}),
    )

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

    @display(description=_("Health"), label=HEALTH_LABELS)
    def health_cell(self, obj):
        return stream_health(obj)

    @display(description=_("Station"), ordering='station__title')
    def station_cell(self, obj):
        return show.station_named(obj.station)

    @display(description=_("Order"), ordering='station_stream_order')
    def order_cell(self, obj):
        return show.order(obj.station_stream_order)

    @display(description=_("Status"), ordering='enabled', label=ENABLED_LABELS)
    def enabled_badge(self, obj):
        return enabled_words(obj.enabled)

    # Moving one up or down the order the apps try them in ------------------------------------------------------

    @action(description=_("Move up"), url_path='move-up', permissions=['move_up'], icon='arrow_upward')
    def move_up(self, request, object_id):
        return self._moved(request, object_id, -1, _("Moved up: the apps try it sooner."))

    @action(description=_("Move down"), url_path='move-down', permissions=['move_down'], icon='arrow_downward')
    def move_down(self, request, object_id):
        return self._moved(request, object_id, 1, _("Moved down: the apps try it later."))

    def has_move_up_permission(self, request, object_id=None):
        return self._can_move(request, object_id, -1)

    def has_move_down_permission(self, request, object_id=None):
        return self._can_move(request, object_id, 1)

    def _can_move(self, request, object_id, step):
        """Whoever may change it, while a stream is there to swap with (none above the first, below the last)."""
        stream = self.get_object(request, object_id) if object_id is not None else None
        if not self.has_change_permission(request, stream):
            return False
        if stream is None:
            return object_id is None
        ids = self._order_of(request, stream.station_id)
        return 0 <= ids.index(stream.pk) + step < len(ids)

    @staticmethod
    def _order_of(request, station_id):
        """The station's streams in the apps' order, read once a request (each row's menu asks)."""
        known = request.__dict__.setdefault('_station_stream_order', {})
        if station_id not in known:
            known[station_id] = station_streams.ordered_ids(station_id)
        return known[station_id]

    def _moved(self, request, object_id, step, done):
        stream = self.get_object(request, object_id)
        if station_streams.move(stream, step):
            self.log_change(request, stream, str(done))
            messages.success(request, done)
        station = reverse(f'{self.admin_site.name}:radio_crestin_stations_change', args=(stream.station_id,))
        return redirect(f'{station}#ui-listening')

    def get_ui_detail_title(self, request, obj):
        return TYPE_WORDS.get(obj.type, obj.type)

    def get_ui_detail_facts(self, request, obj):
        return [DetailRow(_("Stream URL"), obj.stream_url, copy=True)]
