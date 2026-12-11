from django.contrib import admin
from django.utils.translation import gettext_lazy as _
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.pages import DetailRow
from superapp.apps.admin_portal.ui.record import time_html
from ..forms.platform_choices import StationPlatformSettingsForm, platforms_in_words
from ..models import StationPlatformSettings


@admin.register(StationPlatformSettings, site=superapp_admin_site)
class StationPlatformSettingsAdmin(SuperAppModelAdmin):
    """One row. Saving it recomputes where every station shows (signals/station_platforms.py)."""

    form = StationPlatformSettingsForm
    ui_summary = _("The platforms that show a station only once its owner allowed them in its agreement.")
    list_display = ['__str__', 'required_display', 'updated_at']
    fieldsets = (
        (_("Platforms"), {
            'fields': ('permission_required_platforms',),
            'description': _("Saving recomputes where every station shows."),
        }),
    )
    readonly_fields = ['updated_at']

    def has_add_permission(self, request):
        return not StationPlatformSettings.objects.exists() and super().has_add_permission(request)

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        StationPlatformSettings.load()  # so the list always has the row to open
        return super().changelist_view(request, extra_context)

    @display(description=_("Need the station's permission"))
    def required_display(self, obj):
        return platforms_in_words(obj.permission_required_platforms)

    def get_ui_details(self, request, obj):
        return [DetailRow(_("Updated"), time_html(obj.updated_at))]
