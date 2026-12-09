"""Station agreements: who was asked, who answered, and the evidence for the App Store (guideline 5.2.3)."""
import csv
from datetime import timezone as dt_timezone

import unfold.decorators
from django.contrib import admin, messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.admin import SuperAppModelAdmin, SuperAppTabularInline
from superapp.apps.admin_portal.sites import superapp_admin_site
from ..models import AgreementStatus, Platform, StationAgreement, StationAgreementSubmission, Stations
from ..services import station_agreement_emails, station_agreement_terms as terms, station_agreements
from ..tasks.station_agreement_emails import send_station_agreement_request

STATUS_COLORS = {
    AgreementStatus.NOT_SENT: '#6b7280',
    AgreementStatus.SENT: '#2563eb',
    AgreementStatus.OPENED: '#d97706',
    AgreementStatus.ACCEPTED: '#16a34a',
    AgreementStatus.DECLINED: '#dc2626',
}
CSV_COLUMNS = (
    ('Station', lambda a, s: a.station_title),
    ('Status', lambda a, s: a.status),
    ('Sent to', lambda a, s: a.send_to),
    ('Emails sent', lambda a, s: a.sent_count),
    ('Last sent (UTC)', lambda a, s: _utc(a.last_sent_at)),
    ('Answered (UTC)', lambda a, s: _utc(s.created_at) if s else ''),
    ('Decision', lambda a, s: s.decision if s else ''),
    ('Owner type', lambda a, s: s.owner_type if s else ''),
    ('Legal name', lambda a, s: s.legal_name if s else ''),
    ('Tax ID', lambda a, s: s.tax_id if s else ''),
    ('Registration number', lambda a, s: s.registration_number if s else ''),
    ('Address', lambda a, s: s.address if s else ''),
    ('Country', lambda a, s: s.country if s else ''),
    ('Representative', lambda a, s: s.representative_name if s else ''),
    ('Role', lambda a, s: s.representative_role if s else ''),
    ('Email', lambda a, s: s.representative_email if s else ''),
    ('Phone', lambda a, s: s.representative_phone if s else ''),
    ('Music licences', lambda a, s: s.music_licences if s else ''),
    ('Session ID', lambda a, s: s.session_id if s else ''),
    ('Terms version', lambda a, s: s.terms_version if s else ''),
    ('Consents', lambda a, s: ' | '.join(c['key'] for c in s.consents) if s else ''),
    ('IP', lambda a, s: s.ip or '' if s else ''),
    ('User agent', lambda a, s: s.user_agent if s else ''),
)


PLATFORM_NAMES = dict(Platform.choices)


def _csv_cell(value):
    """Answers come from outside: a cell a spreadsheet would run as a formula gets a leading quote."""
    text = '' if value is None else str(value)
    return "'" + text if text[:1] in ('=', '+', '-', '@', '\t', '\r') else text


def _utc(moment) -> str:
    return moment.astimezone(dt_timezone.utc).strftime('%Y-%m-%d %H:%M UTC') if moment else ''


def status_badge(status: str, label) -> str:
    return format_html(
        '<span style="display:inline-block;padding:2px 10px;border-radius:999px;font-size:12px;font-weight:600;'
        'color:#fff;background:{}">{}</span>', STATUS_COLORS.get(status, '#6b7280'), label,
    )


class SubmissionInline(SuperAppTabularInline):
    model = StationAgreementSubmission
    extra = 0
    can_delete = False
    show_change_link = True
    fields = ['created_at', 'decision', 'legal_name', 'representative_name', 'representative_email', 'terms_version', 'ip']
    readonly_fields = fields
    ordering = ('-created_at',)

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(StationAgreement, site=superapp_admin_site)
class StationAgreementAdmin(SuperAppModelAdmin):
    list_display = ['station_title', 'status_display', 'send_to', 'sent_count', 'last_sent_at', 'last_opened_at',
                    'signer_display', 'answered_at']
    list_filter = ['status']
    list_per_page = 100
    search_fields = ['station_title', 'send_to', 'code', 'submissions__representative_name',
                     'submissions__legal_name', 'submissions__representative_email']
    autocomplete_fields = ['station']
    inlines = [SubmissionInline]
    actions = ['send_request', 'regenerate_link']
    actions_list = ['create_missing', 'evidence_report', 'export_csv']
    actions_detail = ['send_request_one', 'open_page']
    readonly_fields = ['status_display', 'page_link', 'sent_count', 'last_sent_at', 'first_opened_at', 'last_opened_at',
                       'answered_at', 'latest_answer_display', 'created_at', 'updated_at']
    fieldsets = [
        (None, {'fields': ['station', 'status_display', 'send_to', 'page_link', 'admin_notes']}),
        (_('Latest answer'), {'fields': ['latest_answer_display']}),
        (_('Activity'), {'fields': ['sent_count', 'last_sent_at', 'first_opened_at', 'last_opened_at', 'answered_at',
                                    'created_at', 'updated_at']}),
    ]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('station', 'latest_submission')

    def get_readonly_fields(self, request, obj=None):
        # The station is chosen once, when the agreement is added by hand.
        return self.readonly_fields + (['station'] if obj else [])

    def has_delete_permission(self, request, obj=None):
        # Answers are evidence: only a superuser deletes an agreement, and never one with answers.
        if obj is not None and obj.submissions.exists():
            return False
        return request.user.is_superuser

    def save_model(self, request, obj, form, change):
        if obj.station_id and not obj.station_title:
            obj.station_title = obj.station.title
        super().save_model(request, obj, form, change)

    # Columns and read-only fields ---------------------------------------------------------------------

    @admin.display(description=_('Status'), ordering='status')
    def status_display(self, obj):
        return status_badge(obj.status, obj.get_status_display())

    @admin.display(description=_('Signed by'))
    def signer_display(self, obj):
        submission = obj.latest_submission
        if submission is None:
            return '-'
        return f'{submission.representative_name} ({submission.legal_name})' if submission.legal_name \
            else submission.representative_name

    @admin.display(description=_("Station's page"))
    def page_link(self, obj):
        if not obj.pk:
            return '-'
        url = terms.page_url(obj.code)
        return format_html('<a href="{0}" target="_blank" rel="noopener noreferrer">{0}</a>', url)

    @admin.display(description=_('Latest answer'))
    def latest_answer_display(self, obj):
        submission = obj.latest_submission
        if submission is None:
            return '-'
        rows = [(_('Decision'), submission.get_decision_display()),
                (_('Answered'), _utc(submission.created_at))]
        rows += station_agreement_emails.answer_rows(submission)
        rows += [(_('Terms version'), submission.terms_version or '-'), (_('IP'), submission.ip or '-'),
                 (_('Browser session'), submission.session_id or '-'), (_('User agent'), submission.user_agent or '-')]
        table = format_html_join(
            '', '<tr><th style="padding:4px 16px 4px 0;text-align:left;vertical-align:top;white-space:nowrap">{}</th>'
                '<td style="padding:4px 0;white-space:pre-wrap">{}</td></tr>', rows,
        )
        consents = format_html_join('', '<li style="margin-bottom:4px">{}</li>',
                                    ((item['text'],) for item in submission.consents))
        return format_html('<table>{}</table>{}', table,
                           format_html('<ul style="list-style:disc;padding-left:20px;margin-top:12px">{}</ul>', consents)
                           if submission.consents else '')

    # Sending ------------------------------------------------------------------------------------------

    @admin.action(description=_('Send the request email (or a reminder)'), permissions=['change'])
    def send_request(self, request, queryset):
        agreements = list(queryset.select_related('station'))
        with_address = [a for a in agreements if a.send_to]
        without_address = [a for a in agreements if not a.send_to]
        if request.POST.get('confirm') != 'yes':
            preview = station_agreement_emails.request_email(with_address[0]) if with_address else None
            return TemplateResponse(request, 'admin/radio_crestin/stationagreement/send_confirmation.html', {
                **self.admin_site.each_context(request),
                'opts': self.model._meta,
                'title': _('Send the agreement request'),
                'with_address': with_address,
                'without_address': without_address,
                'preview': preview,
                'selected_ids': [a.pk for a in agreements],
                'action_name': 'send_request',
                'cancel_url': reverse('admin:radio_crestin_stationagreement_changelist'),
            })
        for agreement in with_address:
            send_station_agreement_request.delay(agreement.pk)
        if with_address:
            messages.success(request, _('%(count)d emails are on their way (about 30 a minute).') %
                             {'count': len(with_address)})
        if without_address:
            messages.warning(request, _('Not sent, no email address: %(names)s') %
                             {'names': ', '.join(str(a) for a in without_address)})
        return None

    @unfold.decorators.action(description=_('Send the request email'), permissions=['change'])
    def send_request_one(self, request, object_id):
        queryset = StationAgreement.objects.filter(pk=object_id)
        response = self.send_request(request, queryset)
        return response or redirect(reverse('admin:radio_crestin_stationagreement_change', args=(object_id,)))

    @unfold.decorators.action(description=_("Open the station's page"), attrs={'target': '_blank'})
    def open_page(self, request, object_id):
        # Opening it from here counts as "opened": the page asks the API like the station would.
        return redirect(terms.page_url(get_object_or_404(StationAgreement, pk=object_id).code))

    @admin.action(description=_('New secret link (the old one stops working)'), permissions=['change'])
    def regenerate_link(self, request, queryset):
        for agreement in queryset:
            station_agreements.regenerate_code(agreement)
        messages.success(request, _('New links for %(count)d agreements.') % {'count': queryset.count()})

    # List actions -------------------------------------------------------------------------------------

    @unfold.decorators.action(description=_('Create for every station'), permissions=['add'])
    def create_missing(self, request):
        created = station_agreements.create_missing()
        messages.success(request, _('Created %(count)d agreements (public, enabled stations without one).') %
                         {'count': created})
        return redirect(reverse('admin:radio_crestin_stationagreement_changelist'))

    @unfold.decorators.action(description=_('Evidence for the App Store'), attrs={'target': '_blank'})
    def evidence_report(self, request):
        agreements = list(StationAgreement.objects.select_related('station', 'latest_submission'))
        accepted = [a for a in agreements if a.status == AgreementStatus.ACCEPTED and a.latest_submission]
        for agreement in accepted:
            submission = agreement.latest_submission
            # Where it shows now: Radio Creștin chooses the platforms for each station.
            shows_on = agreement.station.platforms if agreement.station_id else []
            agreement.platform_names = ', '.join(str(PLATFORM_NAMES.get(key, key)) for key in shows_on)
            agreement.consent_rows = [
                (item['text'], terms.english_text(item['key'], item['text'], submission.terms_version))
                for item in submission.consents
            ]
        others = [a for a in agreements if a not in accepted]
        missing = Stations.objects.filter(disabled=False, is_public=True, agreement__isnull=True).order_by('title')
        return TemplateResponse(request, 'admin/radio_crestin/stationagreement/evidence.html', {
            'generated_at': _utc(timezone.now()),
            'operator': terms.OPERATOR_NAME,
            'contact_email': terms.CONTACT_EMAIL,
            'terms_url': terms.terms_url(),
            'terms_version': terms.TERMS_VERSION,
            'accepted': accepted,
            'others': others,
            'missing': missing,
            'utc': _utc,
        })

    @unfold.decorators.action(description=_('Export (CSV)'))
    def export_csv(self, request):
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="station-agreements-{timezone.now():%Y-%m-%d}.csv"'
        response.write('﻿')  # so spreadsheet apps read the diacritics as UTF-8
        writer = csv.writer(response)
        writer.writerow([name for name, _value in CSV_COLUMNS])
        for agreement in StationAgreement.objects.select_related('latest_submission'):
            writer.writerow([_csv_cell(value(agreement, agreement.latest_submission)) for _name, value in CSV_COLUMNS])
        return response


@admin.register(StationAgreementSubmission, site=superapp_admin_site)
class StationAgreementSubmissionAdmin(SuperAppModelAdmin):
    """Every answer, read-only: the evidence is never edited."""

    list_display = ['station_name', 'decision', 'legal_name', 'representative_name', 'terms_version', 'created_at']
    list_filter = ['decision', 'owner_type', 'terms_version']
    search_fields = ['station_name', 'legal_name', 'representative_name', 'representative_email']
    date_hierarchy = 'created_at'

    def get_readonly_fields(self, request, obj=None):
        return [f.name for f in self.model._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
