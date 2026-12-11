"""A station owner's "My stations": its stations, each with what listeners see of it."""
import unfold.decorators
from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.radio_crestin.admin import station_display as show

from ..access import owner_for
from ..models import PartnerStation
from ..partner_admin import PartnerModelAdmin


@admin.register(PartnerStation, site=superapp_admin_site)
class PartnerStationAdmin(PartnerModelAdmin):
    list_display = ('station_cell', 'status_badge', 'website')
    search_fields = ('title',)
    fields = ('title', 'website', 'stream_url', 'email', 'phone', 'whatsapp', 'description')
    readonly_fields = fields

    def partner_queryset(self, request, queryset):
        owner = owner_for(request)
        if owner is None:
            return queryset.none()
        return queryset.filter(owner=owner).select_related('latest_station_uptime')

    @unfold.decorators.display(description=_("Station"), ordering='title')
    def station_cell(self, obj):
        return show.station_named(obj)

    @unfold.decorators.display(description=_("Status"), label=show.STATION_STATUS_LABELS)
    def status_badge(self, obj):
        return show.station_status(obj)
