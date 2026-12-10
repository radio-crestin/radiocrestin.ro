"""Agreements with radio stations and music producers: who was asked, who answered, and the evidence for the
App Store (guideline 5.2.3)."""
import csv
from datetime import timezone as dt_timezone

import unfold.decorators
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.post_actions import shows_own_page
from superapp.apps.admin_portal.admin import SuperAppModelAdmin, SuperAppTabularInline
from superapp.apps.admin_portal.sites import superapp_admin_site
from ..forms.agreement import AgreementForm
from ..models import Agreement, AgreementAnswer, AgreementKind, AgreementStatus, Platform, Stations
from ..services import agreement_changes, agreement_emails, agreement_terms as terms, agreements
from ..tasks.agreement_emails import send_agreement_request

STATUS_COLORS = {
    AgreementStatus.NOT_SENT: '#6b7280',
    AgreementStatus.SENT: '#2563eb',
    AgreementStatus.OPENED: '#d97706',
    AgreementStatus.ACCEPTED: '#16a34a',
    AgreementStatus.DECLINED: '#dc2626',
}
PLATFORM_NAMES = dict(Platform.choices)
CSV_COLUMNS = (
    ('Kind', lambda a, s: a.kind),
    ('Name', lambda a, s: a.title),
    ('Status', lambda a, s: a.status),
    ('Sent to', lambda a, s: a.send_to),
    ('Emails sent', lambda a, s: a.sent_count),
    ('Last sent (UTC)', lambda a, s: _utc(a.last_sent_at)),
    ('Answered (UTC)', lambda a, s: _utc(s.created_at) if s else ''),
    ('Decision', lambda a, s: s.decision if s else ''),
    ('Public phone', lambda a, s: s.phone if s else ''),
    ('WhatsApp', lambda a, s: s.whatsapp if s else ''),
    ('Facebook', lambda a, s: s.facebook if s else ''),
    ('Owner type', lambda a, s: s.owner_type if s else ''),
    ('Legal name', lambda a, s: s.legal_name if s else ''),
    ('Tax ID', lambda a, s: s.tax_id if s else ''),
    ('Registration number', lambda a, s: s.registration_number if s else ''),
    ('Address', lambda a, s: s.address if s else ''),
    ('Country', lambda a, s: s.country if s else ''),
    ('Songs', lambda a, s: s.catalogue if s else ''),
    ('Rights and licences', lambda a, s: s.rights_info if s else ''),
    ('Representative', lambda a, s: s.representative_name if s else ''),
    ('Role', lambda a, s: s.representative_role if s else ''),
    ('Email', lambda a, s: s.representative_email if s else ''),
    ('Phone', lambda a, s: s.representative_phone if s else ''),
    ('Terms version', lambda a, s: s.terms_version if s else ''),
    ('Consents', lambda a, s: ' | '.join(c['key'] for c in s.consents) if s else ''),
    ('IP', lambda a, s: s.ip or '' if s else ''),
    ('Browser session', lambda a, s: s.session_id if s else ''),
    ('User agent', lambda a, s: s.user_agent if s else ''),
)


def _csv_cell(value):
    """Answers come from outside: a cell a spreadsheet would run as a formula gets a leading quote."""
    text = '' if value is None else str(value)
    return "'" + text if text[:1] in ('=', '+', '-', '@', '\t', '\r') else text


def _utc(moment) -> str:
    return moment.astimezone(dt_timezone.utc).strftime('%Y-%m-%d %H:%M UTC') if moment else ''


def badge(color: str, label) -> str:
    return format_html(
        '<span style="display:inline-block;padding:2px 10px;border-radius:999px;font-size:12px;font-weight:600;'
        'color:#fff;background:{}">{}</span>', color, label,
    )


def status_badge(status: str, label) -> str:
    return badge(STATUS_COLORS.get(status, '#6b7280'), label)


def artwork_url(answer: AgreementAnswer) -> str:
    return reverse('admin:radio_crestin_agreementanswer_artwork', args=(answer.pk,))


def logo_tag(url: str):
    return format_html('<img src="{}" alt="" width="96" height="96" style="border-radius:12px;object-fit:cover;'
                       'background:#1f2937">', url)


class AnswerInline(SuperAppTabularInline):
    model = AgreementAnswer
    extra = 0
    can_delete = False
    show_change_link = True
    fields = ['created_at', 'decision', 'legal_name', 'representative_name', 'representative_email', 'ip',
              'session_id']
    readonly_fields = fields
    ordering = ('-created_at',)

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Agreement, site=superapp_admin_site)
class AgreementAdmin(SuperAppModelAdmin):
    form = AgreementForm
    list_display = ['title', 'kind', 'status_display', 'review_display', 'send_to', 'sent_count', 'last_sent_at', 'last_opened_at',
                    'signer_display', 'answered_at']
    list_filter = ['kind', 'status', 'to_review']
    list_per_page = 100
    search_fields = ['title', 'send_to', 'code', 'answers__representative_name', 'answers__legal_name',
                     'answers__representative_email']
    autocomplete_fields = ['station', 'artist']
    inlines = [AnswerInline]
    actions = ['send_request', 'regenerate_link']
    actions_list = ['create_missing', 'evidence_report', 'export_csv']
    actions_detail = ['review_changes', 'send_request_one', 'open_page']
    readonly_fields = ['status_display', 'page_link', 'sent_count', 'last_sent_at', 'first_opened_at', 'last_opened_at',
                       'answered_at', 'changes_display', 'latest_answer_display', 'created_at', 'updated_at']
    fieldsets = [
        (None, {
            'fields': ['kind', 'station', 'title', 'artist', 'status_display', 'send_to', 'page_link', 'admin_notes'],
            'description': _('A radio station: pick the station. A music producer: write its name and email '
                             '(and link the artist if its songs are already in the catalogue).'),
        }),
        (_('Changes to review'), {'fields': ['changes_display']}),
        (_('Latest answer'), {'fields': ['latest_answer_display']}),
        (_('Activity'), {'fields': ['sent_count', 'last_sent_at', 'first_opened_at', 'last_opened_at', 'answered_at',
                                    'created_at', 'updated_at']}),
    ]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('station', 'latest_answer')

    def get_readonly_fields(self, request, obj=None):
        # The kind and the station are chosen once, when the agreement is added.
        return self.readonly_fields + (['kind', 'station'] if obj else [])

    def has_delete_permission(self, request, obj=None):
        # Answers are evidence: only a superuser deletes an agreement, and never one with answers.
        if obj is not None and obj.answers.exists():
            return False
        return request.user.is_superuser

    def save_model(self, request, obj, form, change):
        if obj.station_id:
            obj.title = obj.station.title
        super().save_model(request, obj, form, change)

    # Columns and read-only fields ---------------------------------------------------------------------

    @admin.display(description=_('Status'), ordering='status')
    def status_display(self, obj):
        return status_badge(obj.status, obj.get_status_display())

    @admin.display(description=_('Review'), ordering='to_review')
    def review_display(self, obj):
        return badge('#7c3aed', _('Changes to review')) if obj.to_review else ''

    @admin.display(description=_('What changed'))
    def changes_display(self, obj):
        answer = obj.latest_answer
        if answer is None:
            return '-'
        if not obj.to_review:
            applied = ', '.join(answer.applied_fields) or _('nothing applied')
            return _('Reviewed on %(when)s: %(applied)s.') % {'when': _utc(answer.reviewed_at), 'applied': applied} \
                if answer.reviewed_at else _('None.')
        labels = ', '.join(change.label for change in agreement_changes.changes(answer))
        return format_html(
            '{} <a href="{}" style="font-weight:600;text-decoration:underline">{}</a>', labels,
            reverse('admin:radio_crestin_agreement_review_changes', args=(obj.pk,)), _('Review them'),
        )

    @admin.display(description=_('Answered by'))
    def signer_display(self, obj):
        answer = obj.latest_answer
        if answer is None:
            return '-'
        return f'{answer.representative_name} ({answer.legal_name})' if answer.legal_name \
            else answer.representative_name

    @admin.display(description=_('Its page'))
    def page_link(self, obj):
        if not obj.pk:
            return '-'
        url = terms.page_url(obj)
        return format_html('<a href="{0}" target="_blank" rel="noopener noreferrer">{0}</a>', url)

    @admin.display(description=_('Latest answer'))
    def latest_answer_display(self, obj):
        answer = obj.latest_answer
        if answer is None:
            return '-'
        rows = [(_('Decision'), answer.get_decision_display()), (_('Answered'), _utc(answer.created_at))]
        rows += agreement_emails.answer_rows(answer)
        rows += [(_('Terms version'), answer.terms_version or '-'), (_('IP'), answer.ip or '-'),
                 (_('Browser session'), answer.session_id or '-'), (_('User agent'), answer.user_agent or '-')]
        table = format_html_join(
            '', '<tr><th style="padding:4px 16px 4px 0;text-align:left;vertical-align:top;white-space:nowrap">{}</th>'
                '<td style="padding:4px 0;white-space:pre-wrap">{}</td></tr>', rows,
        )
        consents = format_html_join('', '<li style="margin-bottom:4px">{}</li>',
                                    ((item['text'],) for item in answer.consents))
        logo = format_html('<div style="margin-top:12px">{}</div>', logo_tag(artwork_url(answer))) \
            if answer.artwork else ''
        return format_html('<table>{}</table>{}{}', table, logo,
                           format_html('<ul style="list-style:disc;padding-left:20px;margin-top:12px">{}</ul>', consents)
                           if answer.consents else '')

    # Reviewing ----------------------------------------------------------------------------------------

    @shows_own_page
    @unfold.decorators.action(description=_('Review changes'), permissions=['change'])
    def review_changes(self, request, object_id):
        agreement = get_object_or_404(Agreement.objects.select_related('station', 'latest_answer'), pk=object_id)
        back = reverse('admin:radio_crestin_agreement_change', args=(agreement.pk,))
        answer = agreement.latest_answer
        if answer is None or agreement.station_id is None:
            messages.info(request, _('No answer from a station to review.'))
            return redirect(back)
        if request.method == 'POST':
            # Apply only what the page showed: answers never change, so its id pins the values.
            if request.POST.get('answer') != str(answer.pk) or answer.reviewed_at is not None:
                messages.warning(request, _('The station sent a new answer, or someone reviewed this one: '
                                            'nothing applied. Review again.'))
                return redirect(request.path)
            applied = agreement_changes.apply(answer, set(request.POST.getlist('apply')), request.user)
            messages.success(request, _('Applied to the station: %(fields)s.') % {'fields': ', '.join(applied)}
                             if applied else _('Nothing applied; the review is closed.'))
            return redirect(back)
        return TemplateResponse(request, 'admin/radio_crestin/agreement/review_changes.html', {
            **self.admin_site.each_context(request),
            'opts': self.model._meta,
            'title': _('Changes from %(name)s') % {'name': agreement.title},
            'agreement': agreement,
            'answer': answer,
            'answered_at': _utc(answer.created_at),
            'changes': agreement_changes.changes(answer),
            'artwork_url': artwork_url(answer) if answer.artwork else '',
            'cancel_url': back,
        })

    # Sending ------------------------------------------------------------------------------------------

    @admin.action(description=_('Send the request email (or a reminder)'), permissions=['change'])
    def send_request(self, request, queryset):
        chosen = list(queryset.select_related('station'))
        with_address = [a for a in chosen if a.send_to]
        without_address = [a for a in chosen if not a.send_to]
        if request.POST.get('confirm') != 'yes':
            preview = agreement_emails.request_email(with_address[0]) if with_address else None
            return TemplateResponse(request, 'admin/radio_crestin/agreement/send_confirmation.html', {
                **self.admin_site.each_context(request),
                'opts': self.model._meta,
                'title': _('Send the request'),
                'with_address': with_address,
                'without_address': without_address,
                'preview': preview,
                'selected_ids': [a.pk for a in chosen],
                'action_name': 'send_request',
                'cancel_url': reverse('admin:radio_crestin_agreement_changelist'),
            })
        for agreement in with_address:
            send_agreement_request.delay(agreement.pk)
        if with_address:
            messages.success(request, _('%(count)d emails are on their way (about 30 a minute).') %
                             {'count': len(with_address)})
        if without_address:
            messages.warning(request, _('Not sent, no email address: %(names)s') %
                             {'names': ', '.join(str(a) for a in without_address)})
        return None

    @unfold.decorators.action(description=_('Send the request email'), permissions=['change'])
    def send_request_one(self, request, object_id):
        response = self.send_request(request, Agreement.objects.filter(pk=object_id))
        return response or redirect(reverse('admin:radio_crestin_agreement_change', args=(object_id,)))

    @shows_own_page
    @unfold.decorators.action(description=_('Open its page'), permissions=['view'], attrs={'target': '_blank'})
    def open_page(self, request, object_id):
        # Opening it from here counts as "opened": the page asks the API like the party would.
        return redirect(terms.page_url(get_object_or_404(Agreement, pk=object_id)))

    @admin.action(description=_('New secret link (the old one stops working)'), permissions=['change'])
    def regenerate_link(self, request, queryset):
        for agreement in queryset:
            agreements.regenerate_code(agreement)
        messages.success(request, _('New links for %(count)d agreements.') % {'count': queryset.count()})

    # List actions -------------------------------------------------------------------------------------

    @unfold.decorators.action(description=_('Create for every station'), permissions=['add'])
    def create_missing(self, request):
        created = agreements.create_missing()
        messages.success(request, _('Created %(count)d agreements (public, enabled stations without one).') %
                         {'count': created})
        return redirect(reverse('admin:radio_crestin_agreement_changelist'))

    # The evidence and the export carry the representatives' details: only for who may view agreements.
    @shows_own_page
    @unfold.decorators.action(description=_('Evidence for the App Store'), permissions=['view'],
                              attrs={'target': '_blank'})
    def evidence_report(self, request):
        everything = list(Agreement.objects.select_related('station', 'latest_answer'))
        accepted = [a for a in everything if a.status == AgreementStatus.ACCEPTED and a.latest_answer]
        for agreement in accepted:
            answer = agreement.latest_answer
            shows_on = agreement.station.platforms if agreement.station_id else []
            agreement.platform_names = ', '.join(str(PLATFORM_NAMES.get(key, key)) for key in shows_on)
            agreement.consent_rows = [
                (item['text'], terms.english_text(agreement.kind, item['key'], item['text']))
                for item in answer.consents
            ]
        others = [a for a in everything if a not in accepted]
        return TemplateResponse(request, 'admin/radio_crestin/agreement/evidence.html', {
            'generated_at': _utc(timezone.now()),
            'operator': terms.OPERATOR_NAME,
            'contact_email': terms.CONTACT_EMAIL,
            'site_url': terms.site_url(),
            'sections': [
                (kind, label, [a for a in accepted if a.kind == kind]) for kind, label in AgreementKind.choices
            ],
            'others': others,
            'missing': Stations.objects.filter(disabled=False, is_public=True, agreement__isnull=True).order_by('title'),
        })

    @shows_own_page
    @unfold.decorators.action(description=_('Export (CSV)'), permissions=['view'])
    def export_csv(self, request):
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="agreements-{timezone.now():%Y-%m-%d}.csv"'
        response.write('﻿')  # so spreadsheet apps read the diacritics as UTF-8
        writer = csv.writer(response)
        writer.writerow([name for name, _value in CSV_COLUMNS])
        for agreement in Agreement.objects.select_related('latest_answer'):
            writer.writerow([_csv_cell(value(agreement, agreement.latest_answer)) for _name, value in CSV_COLUMNS])
        return response


@admin.register(AgreementAnswer, site=superapp_admin_site)
class AgreementAnswerAdmin(SuperAppModelAdmin):
    """Every answer, read-only: the evidence is never edited."""

    list_display = ['name', 'decision', 'legal_name', 'representative_name', 'terms_version', 'created_at']
    list_filter = ['agreement__kind', 'decision', 'owner_type', 'terms_version']
    search_fields = ['name', 'legal_name', 'representative_name', 'representative_email']
    date_hierarchy = 'created_at'

    def get_readonly_fields(self, request, obj=None):
        return [f.name for f in self.model._meta.fields] + ['artwork_preview']

    @admin.display(description=_('New logo'))
    def artwork_preview(self, obj):
        return logo_tag(artwork_url(obj)) if obj.artwork else '-'

    def get_urls(self):
        return [
            path('<int:answer_id>/artwork/', self.admin_site.admin_view(self.artwork_view),
                 name='radio_crestin_agreementanswer_artwork'),
        ] + super().get_urls()

    def artwork_view(self, request, answer_id):
        """The logo an answer sent, from private storage, for the admin's previews."""
        if not self.has_view_permission(request):
            raise PermissionDenied
        answer = get_object_or_404(AgreementAnswer, pk=answer_id)
        if not answer.artwork:
            raise Http404
        with answer.artwork.open('rb') as file:
            response = HttpResponse(file.read(), content_type='image/png')
        response['Cache-Control'] = 'private, max-age=3600'
        response['X-Content-Type-Options'] = 'nosniff'
        return response

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
