"""Session recording (PostHog replays of the app): the rollout settings, one row, and per-device overrides that
force recording on or off (test devices). One section, "Session recording"."""
from django.contrib import admin
from django.db.models import Q
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.pages import DetailRow, QuickFilter

from ..models import SessionRecordingConfig, SessionRecordingOverride

SESSION_RECORDING = (_('Session recording'),
                     ('radio_crestin.sessionrecordingconfig', 'radio_crestin.sessionrecordingoverride'))
ON_LABELS = {True: 'success', False: ''}


def on_off(enabled):
    return enabled, _('On') if enabled else _('Off')


@admin.register(SessionRecordingConfig, site=superapp_admin_site)
class SessionRecordingConfigAdmin(SuperAppModelAdmin):
    list_display = ['__str__', 'state_badge', 'rollout_percentage', 'sample_rate', 'modified_at']
    readonly_fields = ['created_at', 'modified_at']
    fieldsets = (
        (_('Rollout'), {'fields': ('enabled', 'rollout_percentage', 'sample_rate')}),
        (_('Timestamps'), {'fields': ('created_at', 'modified_at'), 'classes': ('ui-form-only', 'collapse')}),
    )
    ui_section = SESSION_RECORDING
    ui_edit_action = 'menu'

    def has_add_permission(self, request):
        # Single-row config: block adding a second one.
        return not SessionRecordingConfig.objects.exists() and super().has_add_permission(request)

    def changelist_view(self, request, extra_context=None):
        """The settings are one row: the list opens it (an empty table only before it exists)."""
        config = SessionRecordingConfig.objects.order_by('pk').first()
        if request.method == 'GET' and config is not None and not request.GET:
            return redirect(reverse('admin:radio_crestin_sessionrecordingconfig_change', args=(config.pk,)))
        return super().changelist_view(request, extra_context)

    @display(description=_('Recording'), ordering='enabled', label=ON_LABELS)
    def state_badge(self, obj):
        return on_off(obj.enabled)

    def get_ui_detail_title(self, request, obj):
        return _('Session recording')

    def get_ui_detail_facts(self, request, obj):
        return []

    def get_ui_key_facts(self, request, obj):
        return [
            DetailRow(_('Recording'), _('On') if obj.enabled else _('Off')),
            DetailRow(_('Devices in the rollout'), f'{obj.rollout_percentage}%'),
            DetailRow(_('Sample rate'), obj.sample_rate),
        ]


@admin.register(SessionRecordingOverride, site=superapp_admin_site)
class SessionRecordingOverrideAdmin(SuperAppModelAdmin):
    list_display = ['device_cell', 'state_badge', 'note', 'modified_at']
    list_filter = ['enabled']
    search_fields = ['device_id', 'note']
    readonly_fields = ['created_at', 'modified_at']
    ordering = ['-modified_at']
    fieldsets = (
        (_('Override'), {'fields': ('device_id', 'enabled', 'note')}),
        (_('Timestamps'), {'fields': ('created_at', 'modified_at'), 'classes': ('ui-form-only', 'collapse')}),
    )
    ui_section = SESSION_RECORDING
    ui_status_column = 'state_badge'
    ui_quick_filters = (
        QuickFilter('on', _('Forced on'), q=Q(enabled=True)),
        QuickFilter('off', _('Forced off'), q=Q(enabled=False)),
    )
    ui_empty_text = _('Add a device ID to record it, or never record it, whatever the rollout says.')

    def get_ui_search_placeholder(self, request):
        return _('Search by device ID or note')

    @display(description=_('Device ID'), ordering='device_id')
    def device_cell(self, obj):
        return obj.device_id

    @display(description=_('Recording'), ordering='enabled', label=ON_LABELS)
    def state_badge(self, obj):
        return on_off(obj.enabled)

    def get_ui_detail_title(self, request, obj):
        return obj.device_id

    def get_ui_detail_facts(self, request, obj):
        return [DetailRow(_('Note'), obj.note or None)]
