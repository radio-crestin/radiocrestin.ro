"""Station owners: who owns which stations, its details, and its update page and email
(docs/station-owner-agreements.md)."""
import unfold.decorators
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.html import format_html, format_html_join
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.utils.post_actions import shows_own_page
from ..models import LEGAL_FIELDS, Agreement, StationOwner
from ..services import station_owners
from . import update_emails
from .agreements import badge, status_badge


class UpdateFilter(admin.SimpleListFilter):
    title = _('Update email')
    parameter_name = 'update'

    def lookups(self, request, model_admin):
        return [
            ('not_sent', _('Not sent')),
            ('waiting', _('Sent, no answer yet')),
            ('accepted', _('Updated')),
            ('declined', _('Asked to be removed')),
            ('to_review', _('Changes to review')),
            ('no_address', _('No email address')),
        ]

    def queryset(self, request, queryset):
        value = self.value()
        if value == 'not_sent':
            return queryset.filter(Q(agreement__isnull=True) | Q(agreement__status='not_sent'))
        if value == 'waiting':
            return queryset.filter(agreement__status__in=['sent', 'opened'])
        if value in ('accepted', 'declined'):
            return queryset.filter(agreement__status=value)
        if value == 'to_review':
            return queryset.filter(agreement__to_review=True)
        if value == 'no_address':
            return queryset.filter(email='')
        return queryset


@admin.register(StationOwner, site=superapp_admin_site)
class StationOwnerAdmin(SuperAppModelAdmin):
    list_display = ['name', 'email', 'stations_display', 'legal_name', 'update_display', 'updated_at']
    list_filter = [UpdateFilter, 'owner_type']
    list_per_page = 100
    search_fields = ['name', 'email', 'legal_name', 'tax_id', 'representative_name', 'stations__title',
                     'stations__slug']
    actions = ['send_update_emails']
    actions_list = ['create_missing']
    actions_detail = ['update_email']
    readonly_fields = ['stations_display', 'update_page_display', 'created_at', 'updated_at']
    fieldsets = [
        (None, {'fields': ['name', 'email', 'stations_display', 'update_page_display', 'admin_notes']}),
        (_('Public contacts'), {
            'fields': ['public_email', 'phone', 'whatsapp'],
            'description': _("Shown for each of its stations that has none of its own (the station's email, phone "
                             "and WhatsApp win)."),
        }),
        (_('Owner'), {
            'fields': ['owner_type', 'legal_name', 'tax_id', 'registration_number', 'address', 'country',
                       'rights_info'],
            'description': _('From its update page (its latest answer); private.'),
        }),
        (_('Representative'), {'fields': ['representative_name', 'representative_role', 'representative_email',
                                           'representative_phone']}),
        (_('Activity'), {'fields': ['created_at', 'updated_at']}),
    ]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('agreement').annotate(
            station_count=Count('stations', filter=Q(stations__disabled=False)))

    # The owner's legal details and representative come from its answers: like them, seeing them needs "view
    # agreement" and changing them (or where we write to it) "change agreement". A station editor may still pick
    # an owner for a station.
    PRIVATE_FIELDSETS = (_('Owner'), _('Representative'))
    PUBLIC_SEARCH = ['name', 'stations__title', 'stations__slug']

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if update_emails.can_view(request):
            return fieldsets
        return [(name, {**options, 'fields': [f for f in options['fields'] if f != 'update_page_display']})
                for name, options in fieldsets if name not in self.PRIVATE_FIELDSETS]

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        return fields if update_emails.can_send(request) else fields + ['email', *LEGAL_FIELDS]

    def get_search_fields(self, request):
        return super().get_search_fields(request) if update_emails.can_view(request) else self.PUBLIC_SEARCH

    def get_list_filter(self, request):
        return super().get_list_filter(request) if update_emails.can_view(request) else []

    def lookup_allowed(self, lookup, value, request=None):
        # The list's ?field=value filters would otherwise tell whether a tax id or a name matches.
        private = {'email', 'agreement', 'answers', *LEGAL_FIELDS}
        if lookup.split('__')[0] in private and not (request and update_emails.can_view(request)):
            return False
        return super().lookup_allowed(lookup, value, request)

    def get_list_display(self, request):
        shown = super().get_list_display(request)
        hidden = {'update_display', 'legal_name', 'email'}
        return shown if update_emails.can_view(request) else [f for f in shown if f not in hidden]

    def has_send_update_email_permission(self, request, obj=None):
        return self.has_view_permission(request) and update_emails.can_send(request)

    # Columns and read-only fields -------------------------------------------------------------------------

    @admin.display(description=_('Stations'), ordering='station_count')
    def stations_display(self, obj):
        stations = station_owners.stations_of(obj) if obj and obj.pk else []
        return format_html_join(', ', '<a href="{}">{}</a>', (
            (reverse('admin:radio_crestin_stations_change', args=(station.pk,)), station.title)
            for station in stations
        )) or '-'

    @admin.display(description=_('Update email'))
    def update_display(self, obj):
        agreement = getattr(obj, 'agreement', None) if obj else None
        if agreement is None:
            return badge('#6b7280', _('Not sent'))
        review = badge('#7c3aed', _('To review')) if agreement.to_review else ''
        return format_html('<div style="display:flex;gap:6px">{}{}</div>',
                           status_badge(agreement.status, agreement.get_status_display()), review)

    @admin.display(description=_('Update page'))
    def update_page_display(self, obj):
        if not obj or not obj.pk:
            return '-'
        return update_emails.update_page(obj, reverse('admin:radio_crestin_stationowner_change', args=(obj.pk,)))

    # The update email -------------------------------------------------------------------------------------

    @shows_own_page  # its page shows the email; sending and marking sent are the page's own POST forms
    @unfold.decorators.action(description=_('Update email'), permissions=['send_update_email'])
    def update_email(self, request, object_id):
        """The owner's update email (one link for all its stations), ready to send or copy."""
        if not self.has_send_update_email_permission(request):
            raise PermissionDenied
        owner = get_object_or_404(StationOwner, pk=object_id)
        back = update_emails.back_url(request, reverse('admin:radio_crestin_stationowner_change', args=(owner.pk,)))
        return update_emails.update_email_page(self, request, owner, back)

    @admin.action(description=_('Send the update email (one per owner)'), permissions=['send_update_email'])
    def send_update_emails(self, request, queryset):
        if not self.has_send_update_email_permission(request):
            raise PermissionDenied
        owners = list(queryset.order_by('name'))
        return update_emails.send_to_owners(
            self, request, owners, action_name='send_update_emails', selected_ids=[owner.pk for owner in owners],
            cancel_url=reverse('admin:radio_crestin_stationowner_changelist'))

    @unfold.decorators.action(description=_('Create for every station'), permissions=['add'])
    def create_missing(self, request):
        created = station_owners.create_missing()
        messages.success(request, _('Created %(count)d owners: one per email for the public, enabled stations '
                                    'without one.') % {'count': created})
        return redirect(reverse('admin:radio_crestin_stationowner_changelist'))

    def has_delete_permission(self, request, obj=None):
        # An owner that answered keeps the evidence: it can't be deleted.
        if obj is not None and Agreement.objects.filter(owner=obj, answers__isnull=False).exists():
            return False
        return super().has_delete_permission(request, obj)
