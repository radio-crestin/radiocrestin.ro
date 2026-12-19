"""Share links: each app user's own link to the player (asculta.radiocrestin.ro/?s=<id>) and the visits it brought.
One section, "Share links": the links (most visited first in "Top shared") and every visit."""
from datetime import timedelta

from django.contrib import admin
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from unfold.contrib.filters.admin import AutocompleteSelectFilter
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.pages import DetailRow, QuickFilter
from superapp.apps.admin_portal.ui.record import time_html

from ..models import ShareLink, ShareLinkVisit

SHARE_LINKS = (_('Share links'), ('radio_crestin.sharelink', 'radio_crestin.sharelinkvisit'))
ACTIVE_LABELS = {True: 'success', False: ''}
TOP_VIEW = 'top'


def user_name(user):
    return user.email or user.anonymous_id or _('User %(id)s') % {'id': user.pk}


def last_week_q():
    return Q(visited_at__gte=timezone.now() - timedelta(days=7))


@admin.register(ShareLink, site=superapp_admin_site)
class ShareLinkAdmin(SuperAppModelAdmin):
    list_display = ['share_cell', 'active_badge', 'user_link', 'visit_count', 'created_at', 'updated_at']
    default_hidden_columns = ('updated_at',)
    list_filter = ['is_active', 'created_at', 'updated_at']
    search_fields = ['share_id', 'user__anonymous_id', 'user__email', 'user__first_name', 'user__last_name']
    readonly_fields = ['share_id', 'visit_count', 'share_url_display', 'created_at', 'updated_at']
    autocomplete_fields = ['user']
    list_select_related = ['user']
    ordering = ['-created_at']
    fieldsets = (
        (_('Share link'), {'fields': ('share_id', 'user', 'is_active', 'share_url_display')}),
        (_('Timestamps'), {'fields': ('visit_count', 'created_at', 'updated_at'),
                           'classes': ('ui-form-only', 'collapse')}),
    )
    ui_section = SHARE_LINKS
    ui_status_column = 'active_badge'
    ui_quick_filters = (
        QuickFilter(TOP_VIEW, _('Top shared'), q=Q(visit_count__gt=0)),
        QuickFilter('inactive', _('Inactive'), q=Q(is_active=False), more=True),
    )
    ui_empty_text = _('A share link appears here when someone shares the app from it.')
    ui_related = (
        ('visits', {'columns': ('visited_at', 'visitor_referer_short', 'visitor_ip'), 'title': _('Latest visits'),
                    'add': False}),
    )

    def has_add_permission(self, request):
        return False  # the app makes them

    def get_ordering(self, request):
        """"Top shared": the most visited first, unless a column is sorted."""
        if request.GET.get('view') == TOP_VIEW and 'o' not in request.GET:
            return ('-visit_count', '-id')
        return super().get_ordering(request)

    def get_ui_search_placeholder(self, request):
        return _('Search by link ID or user')

    @display(description=_('Link'), ordering='share_id')
    def share_cell(self, obj):
        return format_html('<span class="el-mono">{}</span>', obj.share_id)

    @display(description=_('Status'), ordering='is_active', label=ACTIVE_LABELS)
    def active_badge(self, obj):
        return obj.is_active, _('Active') if obj.is_active else _('Inactive')

    @display(description=_('User'), ordering='user__anonymous_id')
    def user_link(self, obj):
        url = reverse('admin:radio_crestin_appusers_change', args=(obj.user_id,))
        return format_html('<a class="el-link" href="{}">{}</a>', url, user_name(obj.user))

    @display(description=_('Share URL'))
    def share_url_display(self, obj):
        if not obj or not obj.pk:
            return ''
        url = obj.get_full_url()
        return format_html('<a class="el-link" href="{}" target="_blank" rel="noopener">{}</a>', url, url)

    # ------------------------------------------------------------ record page

    def get_ui_detail_title(self, request, obj):
        return obj.share_id

    def get_ui_detail_facts(self, request, obj):
        return [DetailRow(_('User'), self.user_link(obj)), DetailRow(_('URL'), obj.get_full_url(), copy=True)]

    def get_ui_key_facts(self, request, obj):
        last = obj.visits.order_by('-visited_at').values_list('visited_at', flat=True).first()
        return [
            DetailRow(_('Unique visits'), obj.visit_count),
            DetailRow(_('Visit records'), obj.visits.count()),
            DetailRow(_('Last visit'), time_html(last) if last else None),
            DetailRow(_('Created'), time_html(obj.created_at)),
        ]


@admin.register(ShareLinkVisit, site=superapp_admin_site)
class ShareLinkVisitAdmin(SuperAppModelAdmin):
    list_display = ['share_link_display', 'visited_at', 'visitor_referer_short', 'visitor_ip', 'visitor_session_id']
    default_hidden_columns = ('visitor_session_id',)
    list_filter = ['visited_at', ('share_link', AutocompleteSelectFilter)]
    search_fields = ['share_link__share_id', 'visitor_ip', 'visitor_session_id', 'visitor_user_agent',
                     'visitor_referer']
    readonly_fields = ['share_link', 'visitor_ip', 'visitor_user_agent', 'visitor_referer', 'visitor_session_id',
                       'visited_at']
    ordering = ['-visited_at']
    list_select_related = ['share_link']
    show_full_result_count = False
    fieldsets = (
        (_('Visit'), {'fields': ('share_link', 'visited_at')}),
        (_('Visitor'), {'fields': ('visitor_ip', 'visitor_session_id', 'visitor_user_agent', 'visitor_referer')}),
    )
    ui_section = SHARE_LINKS
    ui_quick_filters = (QuickFilter('last-week', _('Last 7 days'), q=last_week_q),)
    ui_empty_text = _('A visit appears here when someone opens a share link.')
    ui_edit_action = False

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def get_ui_search_placeholder(self, request):
        return _('Search by link ID, IP or referrer')

    @display(description=_('Share link'), ordering='share_link__share_id')
    def share_link_display(self, obj):
        return format_html('<span class="el-mono">{}</span>', obj.share_link.share_id)

    @display(description=_('Referrer'))
    def visitor_referer_short(self, obj):
        if not obj.visitor_referer:
            return '-'
        return obj.visitor_referer[:50] + '…' if len(obj.visitor_referer) > 50 else obj.visitor_referer

    def get_ui_detail_title(self, request, obj):
        return _('Visit to %(link)s') % {'link': obj.share_link.share_id}

    def get_ui_detail_facts(self, request, obj):
        url = reverse('admin:radio_crestin_sharelink_change', args=(obj.share_link_id,))
        return [DetailRow(_('Share link'), format_html('<a class="el-link" href="{}">{}</a>', url,
                                                       obj.share_link.share_id))]
