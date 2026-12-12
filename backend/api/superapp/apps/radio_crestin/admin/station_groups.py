"""Station groups: the tabs the apps and the website sort stations into ("Toate", "Muzică", "Predici"), in their
order. A group's page lists all its stations in their order there, an ordered list (admin_portal ui/related_lists.py):
drag a station (or move it with the keys) and "Save order"; "Add station" puts one last; tick some and "Remove" takes
them out of the group (the stations stay). The apps follow the saved order (`order` keeps up: utils/apps_order.py).
A tab of the Stations section (STATIONS_SECTION)."""
from django.contrib import admin
from django.db.models import Count
from django.urls import reverse
from django.utils.translation import gettext_lazy as _, ngettext
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.pages import DetailRow
from superapp.apps.admin_portal.ui.record import time_html
from superapp.apps.admin_portal.ui.record_actions import ObjectAction

from ..models import StationGroups
from . import station_display as show
from .stations import STATIONS_SECTION


@admin.register(StationGroups, site=superapp_admin_site)
class StationGroupsAdmin(SuperAppModelAdmin):
    formfield_overrides = show.ONE_LINE_TEXT
    ui_create_description = _("A group the apps and the website sort stations into")
    ui_summary = _("The groups the apps and the website sort stations into, in their order.")
    ui_add_label = _("Add group")
    ui_empty_text = _("Groups appear here once you add them.")
    ui_section = STATIONS_SECTION
    list_display = ['name', 'station_count', 'slug', 'order_cell', 'created_at']  # a phone's card: name, count, slug
    list_filter = ['created_at', 'updated_at']
    search_fields = ['name', 'slug']
    prepopulated_fields = {'slug': ('name',)}
    readonly_fields = ['created_at', 'updated_at']
    fieldsets = (
        (_("Group"), {'fields': ('name', 'slug', 'station_group_order')}),
    )
    # Its stations in their order, edited here (drag, Save order, Add, Remove); each row's place is drawn.
    ui_related = (
        ('station_to_station_groups', {
            'title': _("Stations"),
            'columns': ('station_cell',),
            'order_field': 'station_to_station_group_order',
            'remove': True,
        }),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(stations_in=Count('station_to_station_groups'))

    def get_form(self, request, obj=None, change=False, **kwargs):
        form = super().get_form(request, obj, change=change, **kwargs)
        if 'station_group_order' in form.base_fields:
            form.base_fields['station_group_order'].label = _("Order")
        return form

    @display(description=_("Order"), ordering='station_group_order')
    def order_cell(self, obj):
        return show.order(obj.station_group_order)

    @display(description=_("Stations"), ordering='stations_in')
    def station_count(self, obj):
        count = getattr(obj, 'stations_in', 0)
        return ngettext("%(count)s station", "%(count)s stations", count) % {'count': count}

    def get_ui_detail_title(self, request, obj):
        return obj.name

    def get_ui_detail_facts(self, request, obj):
        return [DetailRow(_("Slug"), obj.slug, mono=True, copy=True)]

    def get_ui_details(self, request, obj):
        return [
            DetailRow(_("ID"), str(obj.pk), mono=True, copy=True),
            DetailRow(_("Stations"), getattr(obj, 'stations_in', None)),
            DetailRow(_("Created"), time_html(obj.created_at)),
            DetailRow(_("Updated"), time_html(obj.updated_at)),
        ]

    def get_object_actions(self, request, obj):
        """"View stations": the stations list filtered to the group, then the usual actions."""
        stations = reverse(f'{self.admin_site.name}:radio_crestin_stations_changelist')
        return [ObjectAction(_("View stations"), f'{stations}?groups__id__exact={obj.pk}', icon='arrow'),
                *super().get_object_actions(request, obj)]
