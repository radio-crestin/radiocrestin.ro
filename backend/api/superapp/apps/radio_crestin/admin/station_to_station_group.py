"""Which groups a station is in, and its order there: the "Groups" table on a station's page (Platforms; "+" adds it to
one, a row opens its form in the drawer, the "…" takes it out) and a group's ordered list (admin/station_groups.py:
"Add station" opens this form without its order, the station goes last). The list redirects: filtered to a station,
to its page; to a group, to the Stations list filtered to it (ListOnStationPage)."""
from django.contrib import admin
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site

from ..models import StationToStationGroup
from . import station_display as show


@admin.register(StationToStationGroup, site=superapp_admin_site)
class StationToStationGroupAdmin(show.ListOnStationPage, show.SearchWords, SuperAppModelAdmin):
    ui_parent = 'station'
    ui_add_label = _("Add station to group")
    ui_empty_text = _("Stations appear here once they are put in a group.")
    list_display = ['station_cell', 'group_cell', 'order_cell', 'created_at']
    default_hidden_columns = ('created_at',)
    list_filter = ['group', 'station', 'created_at']
    search_fields = ['station__title', 'group__name']
    list_select_related = ['station', 'group']
    readonly_fields = ['created_at', 'updated_at']
    ordering = ['group__station_group_order', 'station_to_station_group_order']

    fieldsets = (
        (_("Group membership"), {
            'fields': ('station', 'group', 'station_to_station_group_order'),
        }),
    )

    def get_form(self, request, obj=None, change=False, **kwargs):
        form = super().get_form(request, obj, change=change, **kwargs)
        if 'station_to_station_group_order' in form.base_fields:
            form.base_fields['station_to_station_group_order'].label = _("Order in the group")
        return form

    ui_search_words = _("station or group")  # the search box and "No results"

    def elsewhere(self, request):
        group = show.filtered_to(request, 'group__id__exact')
        stations = reverse(f'{self.admin_site.name}:radio_crestin_stations_changelist')
        return f'{stations}?groups__id__exact={group}' if group else ''

    @display(description=_("Station"), ordering='station__title')
    def station_cell(self, obj):
        return show.station_named(obj.station)

    @display(description=_("Group"), ordering='group__name')
    def group_cell(self, obj):
        return obj.group.name

    @display(description=_("Order"), ordering='station_to_station_group_order')
    def order_cell(self, obj):
        return show.order(obj.station_to_station_group_order)

    def get_ui_detail_title(self, request, obj):
        return f'{obj.station.title} · {obj.group.name}'
