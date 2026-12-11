"""Every song (and listener count) the stations reported, kept for a week: the "Live" section's third list, newest
first, filtered by station and time; a station's page shows its latest five. Written by the scrapers and the streaming
pods only: nothing to add or edit here."""
from django.contrib import admin
from django.utils.translation import gettext_lazy as _
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.pages import DetailRow

from ..models import StationsNowPlayingHistory
from . import station_display as show


# What reported a row's song change.
SOURCES = {'id3_metadata': _("Stream title"), 'scraper': _("Scraper")}


@admin.register(StationsNowPlayingHistory, site=superapp_admin_site)
class StationsNowPlayingHistoryAdmin(show.SearchWords, show.SectionTabsMixin, SuperAppModelAdmin):
    ui_section = show.LIVE_SECTION
    list_display = ['song_cell', 'station_cell', 'started_cell', 'listeners', 'source_cell', 'timestamp']
    default_hidden_columns = ('timestamp',)
    list_filter = [show.titled(StationsNowPlayingHistory, 'timestamp', _("Started")), 'station',
                   show.titled(StationsNowPlayingHistory, 'timestamp_source', _("Source"))]
    search_fields = ['station__title', 'song__name', 'song__artist__name']
    readonly_fields = [
        'timestamp', 'song_started_at', 'station', 'song', 'listeners',
        'start_epoch', 'end_timestamp', 'end_epoch',
        'id3_timestamp', 'scraper_timestamp', 'timestamp_source',
    ]
    list_select_related = ['station', 'song', 'song__artist']
    ordering = ['-timestamp']
    ui_export_date_field = 'timestamp'
    ui_edit_action = False  # every field is the scrapers'
    list_per_page = 25
    # Django's paginator, not Unfold's InfinitePaginator (its count is a sentinel: the pager read "of 9,999,999,999").
    # A filtered list counts only its rows, never the whole history too; unfiltered, a week of rows counts in ms.
    show_full_result_count = False

    fieldsets = (
        (_("Song"), {
            'fields': ('station', 'song', 'timestamp', 'song_started_at', 'listeners')
        }),
        (_("Segments and times"), {
            'fields': ('start_epoch', 'end_timestamp', 'end_epoch'),
            'description': _("Segment numbers are epoch-based (hls_start_number_source=epoch). "
                             "End timestamp is the start of the next now playing entry for this station."),
        }),
        (_("Detection sources"), {
            'fields': ('id3_timestamp', 'scraper_timestamp', 'timestamp_source'),
        }),
    )

    def has_add_permission(self, request):
        return False  # rows come from the scrapers and the streaming pods; the form has nothing to fill in

    ui_search_words = _("station, song or artist")  # the search box and "No results"

    @display(description=_("Song"), ordering='song__name')
    def song_cell(self, obj):
        return show.named(show.song_cover(obj.song), show.song_words(obj.song) or _("No song"))

    @display(description=_("Station"), ordering='station__title')
    def station_cell(self, obj):
        return show.station_named(obj.station)

    @display(description=_("Started"), ordering='timestamp')
    def started_cell(self, obj):
        return show.ago(obj.song_start)

    @display(description=_("Source"), ordering='timestamp_source')
    def source_cell(self, obj):
        return SOURCES.get(obj.timestamp_source, obj.timestamp_source) or None

    def get_ui_detail_title(self, request, obj):
        return show.song_words(obj.song) or _("No song")

    def get_ui_detail_facts(self, request, obj):
        return [DetailRow(_("Station"), obj.station.title, href=show.station_link(request, self, obj.station))]

    def start_epoch(self, obj):
        if obj.timestamp:
            return int(obj.timestamp.timestamp())
        return '-'
    start_epoch.short_description = _("Start Epoch (≈ segment number)")

    def _next_start(self, obj):
        """The next row's timestamp for the station (once per page: both end fields read it)."""
        if not hasattr(obj, '_next_start'):
            obj._next_start = StationsNowPlayingHistory.objects.filter(
                station=obj.station_id,
                timestamp__gt=obj.timestamp,
            ).order_by('timestamp').values_list('timestamp', flat=True).first()
        return obj._next_start

    def end_timestamp(self, obj):
        next_entry = self._next_start(obj)
        if next_entry:
            return next_entry
        return _("(current / no next entry)")
    end_timestamp.short_description = _("End Timestamp")

    def end_epoch(self, obj):
        next_entry = self._next_start(obj)
        if next_entry:
            return int(next_entry.timestamp())
        return '-'
    end_epoch.short_description = _("End Epoch (≈ segment number)")
