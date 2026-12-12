"""A station's extra streams (HLS, proxied, direct), a table on the station's page (Listening); the list redirects to
the station's page (ListOnStationPage). Each opens under its station ("Stations › Aripi Spre Cer"); one is added from
the station's "+" with the station filled in."""
from django.contrib import admin
from django.db.models import Q
from django.utils.translation import gettext_lazy as _
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.pages import DetailRow, QuickFilter

from ..models import StationStreams
from . import station_display as show

ENABLED_LABELS = {True: 'success', False: ''}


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
    list_select_related = ['station']
    readonly_fields = ['created_at', 'updated_at']
    ordering = ['station__station_order', 'station__title', 'station_stream_order']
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
        return obj.get_type_display()

    def get_ui_detail_facts(self, request, obj):
        return [DetailRow(_("Stream URL"), obj.stream_url, copy=True)]
