from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from ..forms.platform_choices import StationPlatformSettingsForm
from ..models import Platform, StationPlatformSettings


@admin.register(StationPlatformSettings, site=superapp_admin_site)
class StationPlatformSettingsAdmin(SuperAppModelAdmin):
    """One row. Saving it recomputes where every station shows (signals/station_platforms.py)."""

    form = StationPlatformSettingsForm
    list_display = ['__str__', 'required_display', 'updated_at']
    fields = ['permission_required_platforms', 'updated_at']
    readonly_fields = ['updated_at']

    def has_add_permission(self, request):
        return not StationPlatformSettings.objects.exists() and super().has_add_permission(request)

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        StationPlatformSettings.load()  # so the list always has the row to open
        return super().changelist_view(request, extra_context)

    @admin.display(description=_("Need the station's permission"))
    def required_display(self, obj):
        labels = dict(Platform.choices)
        return ', '.join(str(labels[key]) for key in obj.permission_required_platforms if key in labels) or _('None')
