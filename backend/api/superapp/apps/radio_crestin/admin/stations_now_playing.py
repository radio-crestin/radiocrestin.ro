"""What a station plays now (one row per station, kept by its scraper or its streaming pod), shown on its station's
page (the header strip and Metadata); the list redirects to Stations (ListOnStationPage). The admin keeps the record
page and its columns: the song with its cover, the station, when the song started and when the station last
reported, its listeners and a badge: Playing, Stale (no new song for STALE_AFTER), No song, Error, Station disabled."""
import json

from django.contrib import admin
from django.db.models import Q
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.pages import DetailRow, QuickFilter

from ..models import StationsNowPlaying
from . import station_display as show


@admin.register(StationsNowPlaying, site=superapp_admin_site)
class StationsNowPlayingAdmin(show.ListOnStationPage, show.SearchWords, SuperAppModelAdmin):
    ui_live = 30
    list_display = ['song_cell', 'station_cell', 'status_badge', 'started_cell', 'reported_cell', 'listeners']
    ui_status_column = 'status_badge'
    list_filter = ['station', show.titled(StationsNowPlaying, 'timestamp', _("Started")),
                   show.titled(StationsNowPlaying, 'updated_at', _("Last report"))]
    search_fields = ['station__title', 'song__name', 'song__artist__name']
    autocomplete_fields = ['song']
    readonly_fields = ['created_at', 'updated_at', 'raw_data', 'error_preview']
    list_select_related = ['station', 'song', 'song__artist']
    ordering = ['station__station_order', 'station__title']
    ui_quick_filters = (
        QuickFilter('stale', _("Stale"), q=show.now_playing_stale_q),
        QuickFilter('errors', _("Errors"), q=Q(error__isnull=False) & ~Q(error=None)),
    )
    ui_edit_action = 'menu'  # written by the scrapers and the streaming pods
    list_per_page = 100  # one row per station

    fieldsets = (
        (_("Now playing"), {
            'fields': ('station', 'song', 'timestamp', 'listeners')
        }),
        (_("Report"), {
            'fields': ('raw_data', 'error_preview'),
            'classes': ('collapse',)
        }),
    )

    def has_add_permission(self, request):
        return False  # every station has its row, made and kept by its scraper or its streaming pod

    ui_search_words = _("station, song or artist")  # the search box and "No results"

    @display(description=_("Song"), ordering='song__name')
    def song_cell(self, obj):
        words = show.song_words(obj.song) or _("No song")
        return show.named(show.song_cover(obj.song, obj), words)

    @display(description=_("Station"), ordering='station__title')
    def station_cell(self, obj):
        return show.station_named(obj.station)

    @display(description=_("Status"), label=show.NOW_PLAYING_LABELS)
    def status_badge(self, obj):
        return show.now_playing_status(obj)

    @display(description=_("Started"), ordering='timestamp')
    def started_cell(self, obj):
        return show.ago(obj.timestamp)

    @display(description=_("Last report"), ordering='updated_at')
    def reported_cell(self, obj):
        return show.ago(obj.updated_at)

    @display(description=_("Error"))
    def error_preview(self, obj):
        if not obj.error:
            return _("No errors")
        return format_html('<pre class="whitespace-pre-wrap text-sm">{}</pre>',
                           json.dumps(obj.error, indent=2, ensure_ascii=False)[:2000])

    def get_ui_detail_title(self, request, obj):
        return show.song_words(obj.song) or _("No song")

    def get_ui_detail_facts(self, request, obj):
        return [DetailRow(_("Station"), obj.station.title, href=show.station_link(request, self, obj.station))]

    def get_ui_key_facts(self, request, obj):
        return [
            DetailRow(_("Started"), show.ago(obj.timestamp)),
            DetailRow(_("Last report"), show.ago(obj.updated_at)),
            DetailRow(_("Listeners"), obj.listeners),
        ]
