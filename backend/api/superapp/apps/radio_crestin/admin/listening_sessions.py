"""Listening sessions: one listener's stretch of one station's stream (HLS requests grouped by the streaming service).
The list opens on the last 24 hours (the table is large); "Active now" is who listens at this moment, the Station
filter answers "who listens to this station"."""
from datetime import timedelta

import unfold.decorators
from django.contrib import admin
from django.db.models import Q
from django.shortcuts import redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.pages import DetailRow, QuickFilter
from superapp.apps.admin_portal.ui.record import time_html

from ..models import ListeningSessions

STATUS_LABELS = {'active': 'success', 'completed': '', 'stopped': 'warning'}
STATUS_TEXT = {'active': _('Active'), 'completed': _('Completed'), 'stopped': _('Stopped')}


def status_of(session):
    if session.is_active:
        return 'active'
    return 'completed' if session.end_time else 'stopped'


def last_day_q():
    return Q(last_activity__gte=timezone.now() - timedelta(days=1))


def duration_text(seconds):
    if not seconds:
        return _('0s')
    hours, minutes, rest = seconds // 3600, seconds % 3600 // 60, seconds % 60
    if hours:
        return f'{hours}h {minutes}m {rest}s'
    return f'{minutes}m {rest}s' if minutes else f'{rest}s'


@admin.register(ListeningSessions, site=superapp_admin_site)
class ListeningSessionsAdmin(SuperAppModelAdmin):
    actions_list = ['delete_all_listening_events']
    list_display = ['session_cell', 'status_badge', 'listener', 'start_time', 'duration_display', 'last_activity',
                    'ip_address', 'anonymous_session_id']
    default_hidden_columns = ('ip_address', 'anonymous_session_id')
    list_filter = ['station', 'is_active', 'start_time', 'end_time']
    list_select_related = ['user', 'station']
    search_fields = ['user__email', 'user__anonymous_id', 'station__title', 'anonymous_session_id', 'ip_address']
    autocomplete_fields = ['user', 'station']
    readonly_fields = ['created_at', 'updated_at', 'duration_display', 'user_agent_display', 'last_activity']
    ordering = ['-last_activity']
    show_full_result_count = False
    fieldsets = (
        (_('Session'), {'fields': ('user', 'station', 'start_time', 'end_time', 'last_activity', 'duration_seconds',
                                   'duration_display', 'is_active')}),
        (_('Listener'), {'fields': ('anonymous_session_id', 'ip_address', 'user_agent', 'user_agent_display',
                                    'referer')}),
        (_('Traffic'), {'fields': ('total_requests', 'bytes_transferred', 'playlist_requests', 'segment_requests'),
                        'classes': ('collapse',)}),
        (_('Additional data'), {'fields': ('info',), 'classes': ('collapse',)}),
        (_('Timestamps'), {'fields': ('created_at', 'updated_at'), 'classes': ('ui-form-only', 'collapse')}),
    )
    ui_status_column = 'status_badge'
    ui_default_view = 'last-day'
    ui_quick_filters = (
        QuickFilter('last-day', _('Last 24 hours'), q=last_day_q),
        QuickFilter('active', _('Active now'), q=Q(is_active=True)),
        QuickFilter('signed-in', _('Signed-in listeners'), q=Q(user__isnull=False), more=True),
    )
    ui_empty_text = _('A session appears here when someone listens to a station’s stream.')

    def get_ui_search_placeholder(self, request):
        return _('Search by station, listener or IP address')

    @display(description=_('Station'), ordering='station__title')
    def session_cell(self, obj):
        return obj.station.title

    @display(description=_('Status'), ordering='is_active', label=STATUS_LABELS)
    def status_badge(self, obj):
        status = status_of(obj)
        return status, STATUS_TEXT[status]

    @display(description=_('Listener'))
    def listener(self, obj):
        if obj.user_id is None:
            return format_html('<span class="text-text-3">{}</span>', _('Anonymous'))
        url = reverse('admin:radio_crestin_appusers_change', args=(obj.user_id,))
        return format_html('<a class="el-link" href="{}">{}</a>', url, obj.user.email or obj.user.anonymous_id or
                           obj.user_id)

    @display(description=_('Duration'), ordering='duration_seconds')
    def duration_display(self, obj):
        return duration_text(obj.duration_seconds)

    @display(description=_('User agent'))
    def user_agent_display(self, obj):
        return obj.user_agent or _('No user agent')

    # ------------------------------------------------------------ record page

    def get_ui_detail_title(self, request, obj):
        return obj.station.title

    def get_ui_detail_facts(self, request, obj):
        return [
            DetailRow(_('Listener'), self.listener(obj)),
            DetailRow(_('Session'), obj.anonymous_session_id or None, mono=True, copy=bool(obj.anonymous_session_id)),
        ]

    def get_ui_key_facts(self, request, obj):
        return [
            DetailRow(_('Started'), time_html(obj.start_time) if obj.start_time else None),
            DetailRow(_('Duration'), duration_text(obj.duration_seconds)),
            DetailRow(_('Last activity'), time_html(obj.last_activity) if obj.last_activity else None),
            DetailRow(_('Requests'), obj.total_requests),
        ]

    @unfold.decorators.action(description=_('Delete all listening sessions'))
    def delete_all_listening_events(self, request):
        ListeningSessions.objects.all().delete()
        return redirect(reverse_lazy('admin:radio_crestin_listeningsessions_changelist'))
