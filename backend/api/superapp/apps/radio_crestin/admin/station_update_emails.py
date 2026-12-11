"""The stations list's side of the update emails, which go to station owners (admin/update_emails.py): a filter,
the station page's link to copy and its "Update email" action (to its owner, with all the owner's stations),
sending to the owners of the selected stations, and putting stations under one owner."""
import unfold.decorators
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.utils.post_actions import shows_own_page
from ..models import AgreementStatus, StationOwner, Stations
from ..services import station_owners
from . import update_emails

CHANGE_OWNERS = 'radio_crestin.change_stationowner'
ADD_OWNERS = 'radio_crestin.add_stationowner'
NEW_OWNER = 'new'


class UpdateEmailFilter(admin.SimpleListFilter):
    title = _('Update email')
    parameter_name = 'update_email'

    def lookups(self, request, model_admin):
        return [
            ('not_sent', _('Not sent')),
            ('waiting', _('Sent, no answer yet')),
            ('opened', _('Opened, no answer yet')),
            ('accepted', _('Updated')),
            ('declined', _('Asked to be removed')),
            ('to_review', _('Changes to review')),
            ('no_address', _('No email address')),
            ('no_owner', _('No owner')),
        ]

    def queryset(self, request, queryset):
        status = {
            'waiting': [AgreementStatus.SENT, AgreementStatus.OPENED],
            'opened': [AgreementStatus.OPENED],
            'accepted': [AgreementStatus.ACCEPTED],
            'declined': [AgreementStatus.DECLINED],
        }
        value = self.value()
        if value == 'not_sent':
            return queryset.filter(Q(owner__agreement__isnull=True) | Q(owner__agreement__status=AgreementStatus.NOT_SENT))
        if value in status:
            return queryset.filter(owner__agreement__status__in=status[value])
        if value == 'to_review':
            return queryset.filter(owner__agreement__to_review=True)
        if value == 'no_address':
            return queryset.filter(Q(owner__email='') | Q(owner__isnull=True, email=''))
        if value == 'no_owner':
            return queryset.filter(owner__isnull=True)
        return queryset


class StationUpdateEmailsMixin:
    """For StationsAdmin: readonly 'update_page_display', the detail action 'update_email' and the actions
    'send_update_emails' and 'same_owner'. The links and emails follow the Agreement permissions."""

    def has_send_update_email_permission(self, request, obj=None):
        return self.has_change_permission(request) and update_emails.can_send(request)

    def has_same_owner_permission(self, request, obj=None):
        return (self.has_change_permission(request) and request.user.has_perm(CHANGE_OWNERS)
                and request.user.has_perm(ADD_OWNERS))

    def get_list_filter(self, request):
        filters = super().get_list_filter(request)
        return filters if update_emails.can_view(request) else [f for f in filters if f is not UpdateEmailFilter]

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if update_emails.can_view(request):
            return fieldsets
        return [(name, {**options, 'fields': [f for f in options['fields'] if f != 'update_page_display']})
                for name, options in fieldsets]

    @admin.display(description=_('Update page'))
    def update_page_display(self, obj):
        """The owner's secret update link (one for all its stations), to copy, and its state."""
        if obj is None or obj.pk is None:
            return '-'
        station_page = reverse('admin:radio_crestin_stations_change', args=(obj.pk,))
        if obj.owner_id is None:
            return _('No owner yet: "Update email" finds or makes one (with the stations that share its email).')
        return update_emails.update_page(obj.owner, station_page)

    # The station's update email ---------------------------------------------------------------------------

    # Its page shows the email; sending and marking sent are the page's own POST forms.
    @shows_own_page
    @unfold.decorators.action(description=_('Update email'), permissions=['send_update_email'])
    def update_email(self, request, object_id):
        """Its owner's update email, with all the owner's stations (a station without an owner gets one)."""
        if not self.has_send_update_email_permission(request):
            raise PermissionDenied
        station = get_object_or_404(Stations, pk=object_id)
        owner = station_owners.owner_for(station)
        back = update_emails.back_url(request, reverse('admin:radio_crestin_stations_change', args=(station.pk,)))
        return update_emails.update_email_page(self, request, owner, back)

    @admin.action(description=_("Send the update email to their owners (one per owner)"),
                  permissions=['send_update_email'])
    def send_update_emails(self, request, queryset):
        if not self.has_send_update_email_permission(request):
            raise PermissionDenied
        stations = list(queryset.order_by('station_order', 'title'))
        owners = [station_owners.owner_for(station) for station in stations]
        return update_emails.send_to_owners(
            self, request, owners, action_name='send_update_emails', selected_ids=[s.pk for s in stations],
            cancel_url=reverse('admin:radio_crestin_stations_changelist'))

    # One owner for several stations -----------------------------------------------------------------------

    @admin.action(description=_('Same owner: put the selected stations under one owner'),
                  permissions=['same_owner'])
    def same_owner(self, request, queryset):
        if not self.has_same_owner_permission(request):
            raise PermissionDenied
        stations = list(queryset.select_related('owner').order_by('station_order', 'title'))
        owners = list(dict.fromkeys(station.owner for station in stations if station.owner_id))
        choice = request.POST.get('owner', str(owners[0].pk) if owners else NEW_OWNER)
        name = request.POST.get('name', '').strip() or station_owners.name_for(stations)
        if request.POST.get('confirm') == 'yes':
            if choice == NEW_OWNER:
                email = next(filter(None, (station_owners.first_email(s.email) for s in stations)), '')
                owner = StationOwner.objects.create(name=name[:200], email=email)
            else:
                owner = get_object_or_404(StationOwner, pk=choice)
            deleted = station_owners.put_under(owner, stations)
            messages.success(request, _('%(count)d stations are now %(owner)s\'s (%(deleted)d empty owners removed).')
                             % {'count': len(stations), 'owner': owner.name, 'deleted': deleted})
            return redirect(reverse('admin:radio_crestin_stationowner_change', args=(owner.pk,)))
        return TemplateResponse(request, 'admin/radio_crestin/stations/same_owner.html', {
            **self.admin_site.each_context(request),
            'opts': self.model._meta,
            'title': _('One owner for %(count)d stations') % {'count': len(stations)},
            'stations': stations,
            'owners': owners,
            'choice': choice,
            'name': name,
            'new_owner': NEW_OWNER,
            'selected_ids': [station.pk for station in stations],
            'action_name': 'same_owner',
            'cancel_url': reverse('admin:radio_crestin_stations_changelist'),
        })
