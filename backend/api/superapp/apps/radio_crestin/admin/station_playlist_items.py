"""The items of playlist (and TV) stations: audio, video and YouTube links in their order, in the "Station setup"
section and as a table on the station's page. A station's owner can replace them all through its playlist API."""
from django.contrib import admin
from django.db.models import Q
from django.utils.translation import gettext_lazy as _
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.pages import DetailRow, QuickFilter

from ..models import StationPlaylistItems
from . import station_display as show
from .station_streams import ENABLED_LABELS, enabled_words


@admin.register(StationPlaylistItems, site=superapp_admin_site)
class StationPlaylistItemsAdmin(show.SearchWords, show.SectionTabsMixin, SuperAppModelAdmin):
    formfield_overrides = show.ONE_LINE_TEXT
    ui_section = show.SETUP_SECTION
    ui_parent = 'station'
    ui_add_label = _("Add playlist item")
    ui_empty_text = _("Playlist stations' items appear here, added from the station's page or through its API.")
    list_display = ['item_cell', 'station_cell', 'type', 'order_cell', 'enabled_badge', 'url', 'created_at']
    default_hidden_columns = ('url', 'created_at')
    ui_status_column = 'enabled_badge'
    list_filter = ['type', 'enabled', 'station', 'created_at']
    search_fields = ['title', 'url', 'station__title']
    list_select_related = ['station']
    readonly_fields = ['created_at', 'updated_at']
    ordering = ['station__station_order', 'station__title', 'playlist_item_order']
    ui_quick_filters = (
        QuickFilter('disabled', _("Disabled"), q=Q(enabled=False)),
    )
    fieldsets = (
        (_("Item"), {'fields': ('station', 'type', 'url', 'title', 'playlist_item_order', 'enabled')}),
        (_("Thumbnail"), {'fields': ('thumbnail', 'thumbnail_url'), 'classes': ('collapse',)}),
    )

    def get_form(self, request, obj=None, change=False, **kwargs):
        form = super().get_form(request, obj, change=change, **kwargs)
        if 'playlist_item_order' in form.base_fields:
            form.base_fields['playlist_item_order'].label = _("Order")
        return form

    ui_search_words = _("title, URL or station")  # the search box and "No results"

    @display(description=_("Item"), ordering='title')
    def item_cell(self, obj):
        return show.named(obj.resolved_thumbnail_url, obj.title or obj.url)

    @display(description=_("Station"), ordering='station__title')
    def station_cell(self, obj):
        return show.station_named(obj.station)

    @display(description=_("Order"), ordering='playlist_item_order')
    def order_cell(self, obj):
        return show.order(obj.playlist_item_order)

    @display(description=_("Status"), ordering='enabled', label=ENABLED_LABELS)
    def enabled_badge(self, obj):
        return enabled_words(obj.enabled)

    def get_ui_detail_title(self, request, obj):
        return obj.title or obj.get_type_display()

    def get_ui_detail_facts(self, request, obj):
        return [DetailRow(_("Media URL"), obj.url, copy=True)]
