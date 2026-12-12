"""Each station's latest uptime check (one row per station, updated by the streaming pods and the uptime task), shown
in the Stations list (its badge, "Down for 2 h"; latency, last check and problem as columns to choose) and on each
station's page (Listening). Its list redirects there (ListOnStationPage), each of its tabs to the Stations list's
(Down, Not reporting, Not checked; Up to Live). The admin keeps the record page and its columns."""
from django.contrib import admin
from django.db.models import Q
from django.utils.translation import gettext_lazy as _
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.pages import DetailRow, QuickFilter

from ..models import StationsUptime
from . import station_display as show


@admin.register(StationsUptime, site=superapp_admin_site)
class StationsUptimeAdmin(show.ListOnStationPage, show.SearchWords, SuperAppModelAdmin):
    stations_views = {'up': 'live', 'down': 'down', 'not_reporting': 'not_reporting', 'not_checked': 'not_checked'}
    ui_live = 30
    list_display = ['station_cell', 'status_badge', 'since_cell', 'latency_cell', 'checked_cell', 'checked_by_cell',
                    'problem_cell']
    ui_status_column = 'status_badge'
    list_filter = [show.titled(StationsUptime, 'is_up', _("Up")), 'station',
                   show.titled(StationsUptime, 'timestamp', _("Checked"))]
    search_fields = ['station__title']
    readonly_fields = ['created_at', 'updated_at', 'raw_data', 'status_since']
    list_select_related = ['station']
    # Down first (a disabled station's last check doesn't count), then as the stations are ordered.
    ordering = ['station__disabled', 'is_up', 'station__station_order', 'station__title']
    DOWN_VIEW = 'down'
    # The Down tab: the station down the longest first.
    DOWN_ORDERING = ['status_since', 'station__station_order', 'station__title']
    ui_quick_filters = (
        QuickFilter('up', _("Up"), q=show.uptime_up_q),
        QuickFilter(DOWN_VIEW, _("Down"), q=Q(is_up=False, station__disabled=False)),
        QuickFilter('not_reporting', _("Not reporting"), q=show.uptime_not_reporting_q),
        QuickFilter('not_checked', _("Not checked"), q=show.uptime_not_checked_q),
    )
    ui_edit_action = 'menu'  # written by the streaming pods and the uptime task
    list_per_page = 100  # one row per station

    fieldsets = (
        (_("Check"), {
            'fields': ('station', 'timestamp', 'is_up', 'status_since', 'latency_ms')
        }),
        (_("Report"), {
            'fields': ('raw_data',),
            'classes': ('collapse',)
        }),
    )

    def get_ordering(self, request):
        if request.GET.get('view') == self.DOWN_VIEW:
            return self.DOWN_ORDERING
        return super().get_ordering(request)

    def has_add_permission(self, request):
        return False  # every station has its row, made and kept by its streaming pod or the uptime task

    ui_search_words = _("station")  # the search box and "No results"

    @display(description=_("Station"), ordering='station__title')
    def station_cell(self, obj):
        return show.station_named(obj.station)

    @display(description=_("Status"), ordering='is_up', label=show.UPTIME_LABELS)
    def status_badge(self, obj):
        return show.uptime_status(obj)

    @display(description=_("Since"), ordering='status_since')
    def since_cell(self, obj):
        return show.ago(show.state_since(obj))

    @display(description=_("Latency"), ordering='latency_ms')
    def latency_cell(self, obj):
        return show.latency(obj)

    @display(description=_("Checked"), ordering='timestamp')
    def checked_cell(self, obj):
        return show.ago(obj.timestamp)

    @display(description=_("Checked by"))
    def checked_by_cell(self, obj):
        return show.uptime_checked_by(obj)

    @display(description=_("Problem"))
    def problem_cell(self, obj):
        return show.uptime_problem(obj) or None

    def get_ui_detail_title(self, request, obj):
        return obj.station.title

    def get_ui_detail_facts(self, request, obj):
        return [DetailRow(_("Station"), _("View station"), href=show.station_link(request, self, obj.station))]

    def get_ui_key_facts(self, request, obj):
        return [
            DetailRow(_("Since"), show.ago(show.state_since(obj))),
            DetailRow(_("Latency"), show.latency(obj)),
            DetailRow(_("Checked"), show.ago(obj.timestamp)),
            DetailRow(_("Checked by"), show.uptime_checked_by(obj)),
        ]
