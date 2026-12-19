"""App users: every device that registered with the app (anonymous) and the people who signed in. The list answers
who uses the app now, on what, and who can get a notification; a user's page links to their listening sessions,
reviews and share link."""
from datetime import timedelta

import unfold.decorators
from django.contrib import admin, messages
from django.core.exceptions import ObjectDoesNotExist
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
from superapp.apps.admin_portal.ui import record
from superapp.apps.admin_portal.ui.record import DetailSection, time_html

from ..models import AppUsers

TYPE_LABELS = {'registered': 'info', 'anonymous': ''}
TYPE_TEXT = {'registered': _('Registered'), 'anonymous': _('Anonymous')}
PLATFORM_NAMES = {'android': 'Android', 'ios': 'iOS'}


def registered_q():
    return Q(email__isnull=False) & ~Q(email='')


def anonymous_q():
    return (Q(email__isnull=True) | Q(email='')) & Q(anonymous_id__isnull=False)


def seen_today_q():
    return Q(device_last_seen_at__gte=timezone.now() - timedelta(days=1))


def push_q():
    return Q(device_fcm_token__isnull=False) & ~Q(device_fcm_token='')


class IsAnonymousFilter(admin.SimpleListFilter):
    title = _('User type')
    parameter_name = 'user_type'

    def lookups(self, request, model_admin):
        return (('anonymous', _('Anonymous')), ('registered', _('Registered')))

    def queryset(self, request, queryset):
        if self.value() == 'anonymous':
            return queryset.filter(anonymous_q())
        if self.value() == 'registered':
            return queryset.filter(registered_q())
        return queryset


class PlatformFilter(admin.SimpleListFilter):
    """Fixed choices: the default filter would scan every row for its distinct platforms.

    Filters the field named by parameter_name; subclass and override it for another model.
    """
    title = _('Device platform')
    parameter_name = 'device_platform'

    def lookups(self, request, model_admin):
        return tuple(PLATFORM_NAMES.items())

    def queryset(self, request, queryset):
        return queryset.filter(**{f'{self.parameter_name}__iexact': self.value()}) if self.value() else queryset


def kind_of(user):
    return 'registered' if user.email and user.email.strip() else 'anonymous'


@admin.register(AppUsers, site=superapp_admin_site)
class AppUsersAdmin(SuperAppModelAdmin):
    list_display = ['user_cell', 'type_badge', 'platform_cell', 'device_model', 'device_app_version',
                    'device_country', 'device_last_seen_at', 'created_at', 'id', 'is_active']
    # Until a person chooses them (Table settings): the table fits 1280 px, its primary column 10rem or wider.
    default_hidden_columns = ('id', 'is_active', 'device_model', 'device_country', 'created_at')
    list_filter = ['is_active', PlatformFilter, IsAnonymousFilter, 'device_country', 'device_last_seen_at',
                   'created_at']
    # The table holds every device: don't count it twice per page, and skip the raw JSON on the list.
    show_full_result_count = False
    list_per_page = 50
    search_fields = ['email', 'anonymous_id', 'device_model', 'device_manufacturer', 'device_fcm_token']
    readonly_fields = [
        'created_at', 'modified_at', 'date_joined',
        # Device fields are written by the app via the registration API.
        'device_platform', 'device_model', 'device_manufacturer',
        'device_os_version', 'device_app_version', 'device_build_number',
        'device_locale', 'device_timezone', 'device_is_physical',
        'device_fcm_token', 'device_last_ip', 'device_info',
        'device_first_seen_at', 'device_last_seen_at',
    ]
    ordering = ['-created_at']
    actions_list = ['delete_anonymous_users']
    fieldsets = (
        (_('User'), {'fields': ('email', 'first_name', 'last_name', 'anonymous_id')}),
        (_('Status'), {'fields': ('is_active', 'is_staff', 'is_superuser')}),
        (_('Device'), {'fields': (
            'device_platform', 'device_model', 'device_manufacturer', 'device_os_version', 'device_app_version',
            'device_build_number', 'device_locale', 'device_timezone', 'device_is_physical', 'device_last_ip',
            'device_first_seen_at', 'device_last_seen_at',
        )}),
        (_('Push'), {'fields': ('device_fcm_token',), 'classes': ('collapse',)}),
        (_('Contact'), {'fields': ('phone_number', 'checkout_phone_number', 'address'), 'classes': ('collapse',)}),
        (_('Verification'), {'fields': ('email_verified', 'phone_number_verified', 'anonymous_id_verified'),
                              'classes': ('collapse',)}),
        (_('Raw device info'), {'fields': ('device_info',), 'classes': ('collapse',)}),
        (_('Timestamps'), {'fields': ('created_at', 'modified_at', 'date_joined', 'last_login'),
                           'classes': ('ui-form-only', 'collapse')}),
    )
    ui_status_column = 'type_badge'
    ui_quick_filters = (
        QuickFilter('seen-today', _('Seen today'), q=seen_today_q),
        QuickFilter('registered', _('Registered'), q=registered_q),
        QuickFilter('anonymous', _('Anonymous'), q=anonymous_q),
        QuickFilter('push', _('Can get notifications'), q=push_q, more=True),
        QuickFilter('android', _('Android'), q=Q(device_platform__iexact='android'), more=True),
        QuickFilter('ios', _('iOS'), q=Q(device_platform__iexact='ios'), more=True),
    )
    ui_empty_text = _('A device appears here when the app registers it.')
    ui_related = (
        ('listening_sessions', {'columns': ('station', 'status_badge', 'start_time', 'duration_display'),
                                'title': _('Listening sessions'), 'add': False}),
        ('radio_reviews', {'columns': ('stars_display', 'station', 'message_preview', 'created_at'),
                           'title': _('Reviews'), 'add': False}),
    )

    def get_fieldsets(self, request, obj=None):
        """The record page leaves out the rare sections that are empty (an anonymous device has no contact details,
        no verification and often no raw device info); the form keeps them all."""
        fieldsets = super().get_fieldsets(request, obj)
        if obj is None or not record.wants_record_page(request):
            return fieldsets
        return [(name, options) for name, options in fieldsets
                if 'collapse' not in options.get('classes', ()) or 'ui-form-only' in options.get('classes', ())
                or any(getattr(obj, field) not in (None, '', {}, []) for field in options['fields'])]

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if request.resolver_match and request.resolver_match.url_name.endswith('_changelist'):
            queryset = queryset.defer('device_info')
        return queryset

    def get_ui_search_placeholder(self, request):
        return _('Search by email, device ID or model')

    @display(description=_('User'), ordering='email')
    def user_cell(self, obj):
        return obj.email or obj.anonymous_id or _('User %(id)s') % {'id': obj.pk}

    @display(description=_('Type'), label=TYPE_LABELS)
    def type_badge(self, obj):
        kind = kind_of(obj)
        return kind, TYPE_TEXT[kind]

    @display(description=_('Platform'), ordering='device_platform')
    def platform_cell(self, obj):
        platform = (obj.device_platform or '').lower()
        return PLATFORM_NAMES.get(platform, obj.device_platform or '')

    # ------------------------------------------------------------ record page

    def get_ui_detail_title(self, request, obj):
        return obj.email or _('Anonymous device')

    def get_ui_detail_facts(self, request, obj):
        device = ' · '.join(filter(None, [self.platform_cell(obj), obj.device_model, obj.device_app_version and
                                          _('app %(version)s') % {'version': obj.device_app_version}]))
        return [
            DetailRow(_('Device ID'), obj.anonymous_id or None, mono=True, copy=bool(obj.anonymous_id)),
            DetailRow(_('Device'), device or None),
        ]

    def get_ui_key_facts(self, request, obj):
        return [
            DetailRow(_('Last seen'), time_html(obj.device_last_seen_at) if obj.device_last_seen_at else None),
            DetailRow(_('First seen'), time_html(obj.device_first_seen_at) if obj.device_first_seen_at else None),
            DetailRow(_('Country'), obj.device_country or None),
            DetailRow(_('Notifications'), _('Yes') if obj.device_fcm_token else _('No push token')),
        ]

    def get_ui_detail_sections(self, request, obj):
        """The user's share link, when they made one (a link the app shares, with the visits it brought)."""
        try:
            link = obj.share_link
        except ObjectDoesNotExist:
            return []
        url = reverse('admin:radio_crestin_sharelink_change', args=(link.pk,))
        return [DetailSection(str(_('Share link')), [
            DetailRow(_('Link'), format_html('<a class="el-link" href="{}">{}</a>', url, link.share_id)),
            DetailRow(_('Visits'), link.visit_count),
        ])]

    @unfold.decorators.action(description=_('Delete all anonymous users'))
    def delete_anonymous_users(self, request):
        """Deletes the anonymous users the list shows now (its search, filters and view)."""
        changelist = self.get_changelist_instance(request)
        anonymous_users = changelist.get_queryset(request).filter(anonymous_q())
        count = anonymous_users.count()
        if count == 0:
            self.message_user(request, _('No anonymous users found with current filters.'), messages.WARNING)
        else:
            anonymous_users.delete()
            self.message_user(request, _('%(count)s anonymous users deleted.') % {'count': count}, messages.SUCCESS)
        return redirect(reverse_lazy('admin:radio_crestin_appusers_changelist'))

    def has_add_permission(self, request):
        return False  # the app registers its device (POST /api/v1/devices/register/): staff never add one

    def has_delete_permission(self, request, obj=None):
        return True
