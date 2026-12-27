"""Station owners: who owns which stations, its details, and its update page and email
(docs/station-owner-agreements.md)."""
from contextvars import ContextVar

import unfold.decorators
from django.contrib import admin, messages
from django.contrib.admin.utils import flatten_fieldsets
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.html import format_html_join
from django.utils.translation import gettext_lazy as _, ngettext, pgettext_lazy

from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.pages import Action, DetailRow, NextStep, QuickFilter
from superapp.apps.admin_portal.ui.record import DetailSection, time_html
from superapp.apps.admin_portal.ui.record_actions import ObjectAction
from superapp.apps.admin_portal.utils.post_actions import shows_own_page
from superapp.apps.partners.services import staff as partner_staff
from ..forms import owner_stations
from ..forms.station_owner import StationOwnerForm
from ..models import LEGAL_FIELDS, Agreement, AgreementStatus, StationOwner
from ..services import station_owners
from ..widgets import RightsField
from . import update_emails
from .agreements import PARTNERS_SECTION, STATUS_LABELS, STATUS_TONES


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


# Where each owner stands: tabs only for who may view agreements (the station editors see the owners alone).
OWNER_VIEWS = (
    QuickFilter('to_review', _('Changes to review'), q=Q(agreement__to_review=True)),
    QuickFilter('waiting', _('Waiting for an answer'),
                q=Q(agreement__status__in=[AgreementStatus.SENT, AgreementStatus.OPENED])),
    QuickFilter('not_sent', _('Not sent'), q=Q(agreement__isnull=True) | Q(agreement__status=AgreementStatus.NOT_SENT)),
    QuickFilter('accepted', _('Accepted'), q=Q(agreement__status=AgreementStatus.ACCEPTED)),
    QuickFilter('declined', _('Declined'), q=Q(agreement__status=AgreementStatus.DECLINED), more=True),
    QuickFilter('no_address', _('No email address'), q=Q(email=''), more=True),
)
_shows_views = ContextVar('station_owner_views', default=False)


@admin.register(StationOwner, site=superapp_admin_site)
class StationOwnerAdmin(SuperAppModelAdmin):
    form = StationOwnerForm
    ui_section = PARTNERS_SECTION
    ui_summary = _("Station owners, their partner accounts and the status of their acceptance of the terms.")
    ui_add_label = _("Add station owner")
    ui_create_description = _("A person or organisation that owns stations")
    ui_empty_text = _("Owners appear here once made: \"Create for every station\", or from a station's \"Update email\".")
    list_display = ['name', 'email', 'login_display', 'stations_display', 'legal_name', 'update_display',
                    'review_display', 'updated_at']
    list_select_related = ['agreement']
    list_filter = [UpdateFilter, 'owner_type']
    list_per_page = 100
    ordering = ['name']
    search_fields = ['name', 'email', 'legal_name', 'tax_id', 'representative_name', 'stations__title',
                     'stations__slug']
    actions = ['send_update_emails']
    actions_list = ['create_missing']
    actions_detail = ['update_email']
    ui_related = (
        ('stations', {'columns': ('station_cell', 'status_badge', 'type_cell'), 'title': _('Stations'), 'add': False}),
        ('contact_messages', {'columns': ('subject', 'status_badge', 'created_at'), 'title': _('Stations it asked to add'),
                              'add': False}),
    )
    readonly_fields = ['stations_display', 'update_page_display', 'created_at', 'updated_at']
    fieldsets = [
        (None, {'fields': ['name', 'email', 'owner_stations', 'update_page_display', 'admin_notes']}),
        (_('Public contacts'), {
            'fields': ['public_email', 'phone', 'whatsapp'],
            'description': _("Shown for each of its stations that has none of its own (the station's email, phone "
                             "and WhatsApp win)."),
        }),
        (_('Owner'), {
            'fields': ['owner_type', 'legal_name', 'tax_id', 'registration_number', 'address', 'country',
                       'rights_info'],
            'description': _('From the partner portal (or its latest answer on the old page); private.'),
        }),
        (_('Representative'), {'fields': ['representative_name', 'representative_role', 'representative_phone']}),
        (_('Activity'), {'fields': ['created_at', 'updated_at'], 'classes': ('ui-aside', 'collapse')}),
    ]

    @property
    def ui_quick_filters(self):
        return OWNER_VIEWS if _shows_views.get() else ()

    def changelist_view(self, request, extra_context=None):
        token = _shows_views.set(update_emails.can_view(request))
        try:
            response = super().changelist_view(request, extra_context)
            return response.render() if hasattr(response, 'render') and not response.is_rendered else response
        finally:
            _shows_views.reset(token)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('agreement').annotate(
            station_count=Count('stations', filter=Q(stations__disabled=False)),
            **partner_staff.login_annotations('agreement'))

    # The owner's legal details and representative come from its answers: like them, seeing them needs "view
    # agreement" and changing them (or where we write to it) "change agreement". A station editor may still pick
    # an owner for a station.
    PRIVATE_FIELDSETS = (_('Owner'), _('Representative'))
    PUBLIC_SEARCH = ['name', 'stations__title', 'stations__slug']

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        # Its stations to tick (forms/owner_stations.py) once it exists, for who may move stations; else as links.
        stations = 'stations_display' if obj is not None and not owner_stations.can_move(request) else (
            owner_stations.FIELD if obj is not None else None)
        fieldsets = [(name, {**options, 'fields': [stations if f == owner_stations.FIELD else f
                                                   for f in options['fields'] if f != owner_stations.FIELD or stations]})
                     for name, options in fieldsets]
        if update_emails.can_view(request):
            return fieldsets
        return [(name, {**options, 'fields': [f for f in options['fields'] if f != 'update_page_display']})
                for name, options in fieldsets if name not in self.PRIVATE_FIELDSETS]

    def get_form(self, request, obj=None, change=False, **kwargs):
        form = super().get_form(request, obj, change=change, **kwargs)
        return owner_stations.only_if_shown(form, kwargs.get('fields') or flatten_fieldsets(
            self.get_fieldsets(request, obj)))

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        owner_stations.save_and_say(request, form, form.instance)

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        return fields if update_emails.can_send(request) else fields + ['email', *LEGAL_FIELDS]

    def get_search_fields(self, request):
        return super().get_search_fields(request) if update_emails.can_view(request) else self.PUBLIC_SEARCH

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name == 'rights_info':  # the partner's list of choices; staff may leave it empty
            return RightsField(label=db_field.verbose_name, required=False)
        return super().formfield_for_dbfield(db_field, request, **kwargs)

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
        hidden = {'update_display', 'review_display', 'legal_name', 'email', 'login_display'}
        return shown if update_emails.can_view(request) else [f for f in shown if f not in hidden]

    def has_send_update_email_permission(self, request, obj=None):
        return self.has_view_permission(request) and update_emails.can_send(request)

    # Columns and read-only fields -------------------------------------------------------------------------

    @admin.display(description=_('Stations'), ordering='station_count')
    def stations_display(self, obj):
        stations = station_owners.stations_of(obj) if obj and obj.pk else []
        return format_html_join(', ', '<a class="el-link" href="{}">{}</a>', (
            (reverse('admin:radio_crestin_stations_change', args=(station.pk,)), station.title)
            for station in stations
        )) or '-'

    @admin.display(description=_('Partner login'))
    def login_display(self, obj):
        """Its user, where it stands (invited, active, …), a link to the user's page (partners services/staff.py)."""
        return partner_staff.login_cell(obj)

    @display(description=_('Update email'), label=STATUS_LABELS)
    def update_display(self, obj):
        agreement = getattr(obj, 'agreement', None) if obj else None
        if agreement is None:
            return AgreementStatus.NOT_SENT, _('Not sent')
        return agreement.status, agreement.get_status_display()

    @display(description=pgettext_lazy('changes to check', 'Review'), label={'review': 'primary'})
    def review_display(self, obj):
        agreement = getattr(obj, 'agreement', None) if obj else None
        return ('review', _('To review')) if agreement is not None and agreement.to_review else None

    @admin.display(description=_('Update page'))
    def update_page_display(self, obj):
        if not obj or not obj.pk:
            return '-'
        return update_emails.update_page(obj, reverse('admin:radio_crestin_stationowner_change', args=(obj.pk,)))

    # The record page --------------------------------------------------------------------------------------

    def _agreement(self, obj):
        return Agreement.objects.select_related('latest_answer').filter(owner=obj).first()

    def get_ui_detail_facts(self, request, obj):
        count = len(station_owners.stations_of(obj))
        facts = [DetailRow(_('Stations'), ngettext('%(count)d station', '%(count)d stations', count) % {'count': count})]
        if obj.email and update_emails.can_view(request):
            facts.append(DetailRow(_('Email'), obj.email, copy=True))
            login = partner_staff.login_of(self._agreement(obj))
            facts.append(DetailRow(_('Partner login'), login.words, href=login.url))
        return facts

    def get_ui_detail_badges(self, request, obj):
        if not update_emails.can_view(request):
            return []
        agreement = self._agreement(obj)
        if agreement is None:
            return [('neutral', _('Not sent'))]
        badges = [(STATUS_TONES.get(agreement.status, 'neutral'), agreement.get_status_display())]
        if agreement.to_review:
            badges.append(('brand', _('Changes to review')))
        return badges

    def get_ui_detail_sections(self, request, obj):
        if not update_emails.can_view(request):
            return []
        agreement = self._agreement(obj)
        rows = [DetailRow(_('Not made yet'), _('"Update email" makes it'))] if agreement is None else [
            DetailRow(_('Status'), agreement.get_status_display(),
                      href=reverse('admin:radio_crestin_agreement_change', args=(agreement.pk,))),
            DetailRow(_('Emails sent'), agreement.sent_count),
            DetailRow(_('Last opened'), time_html(agreement.last_opened_at) if agreement.last_opened_at else _('Never')),
            DetailRow(_('Answered'), time_html(agreement.answered_at) if agreement.answered_at else _('Not yet')),
        ]
        sections = [DetailSection(str(_('Agreement')), rows)]
        if agreement is not None:
            sections += [DetailSection(str(_('Partner login')), partner_staff.account_rows(agreement)),
                         DetailSection(str(_('Terms')), partner_staff.terms_rows(agreement))]
        return sections

    def get_ui_next_step(self, request, obj):
        agreement = self._agreement(obj)
        if agreement is not None and agreement.to_review and update_emails.can_send(request):
            return NextStep(_('Changes to review'), _('Its latest answer changes details the apps show.'),
                            Action(_('Review changes'), reverse('admin:radio_crestin_agreement_review_changes',
                                                                args=(agreement.pk,)), variant='primary'))
        return None

    def get_object_actions(self, request, obj):
        """Review changes while an answer waits, the update email, its agreement; then Edit, history, Delete."""
        found = []
        agreement = self._agreement(obj)
        if agreement is not None and agreement.to_review and update_emails.can_send(request):
            found.append(ObjectAction(_('Review changes'), reverse(
                'admin:radio_crestin_agreement_review_changes', args=(agreement.pk,)), kind='primary', icon='check'))
        if self.has_send_update_email_permission(request):
            found.append(ObjectAction(_('Update email'), update_emails.update_email_url(obj), icon='mail'))
        if agreement is not None and update_emails.can_view(request):
            found.append(ObjectAction(_('Open agreement'), reverse('admin:radio_crestin_agreement_change',
                                                                   args=(agreement.pk,)), icon='file'))
        return found + [action for action in super().get_object_actions(request, obj)
                        if str(action.label) != str(_('Update email'))]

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
        # An owner that answered, or decided on the terms, keeps the evidence: it can't be deleted.
        if obj is not None and Agreement.objects.filter(owner=obj).filter(
                Q(answers__isnull=False) | Q(terms_decisions__isnull=False)).exists():
            return False
        return super().has_delete_permission(request, obj)
