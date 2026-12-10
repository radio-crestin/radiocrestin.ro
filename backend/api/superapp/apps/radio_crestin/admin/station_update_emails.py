"""The stations list's side of the update emails (Agreements): who was asked, each station's email ready to
send or copy, one email for several stations, and the station's update link to copy."""
from urllib.parse import quote

import unfold.decorators
from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.html import format_html
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.post_actions import shows_own_page
from ..models import Agreement, AgreementStatus, Stations
from ..services import agreement_emails, agreement_terms as terms, agreements
from ..tasks.agreement_emails import send_agreement_request, send_agreement_requests_together
from .agreements import _utc, badge, status_badge

# The copy buttons' script: static/radio_crestin/admin/buttons.js (BUTTONS_JS), loaded by the pages that show them.
BUTTONS_JS = 'radio_crestin/admin/buttons.js'
BUTTON_STYLE = ('display:inline-flex;align-items:center;padding:2px 10px;border-radius:6px;font-size:12px;'
                'font-weight:600;border:1px solid rgba(127,127,127,.4);white-space:nowrap;cursor:pointer')


def copy_button(text: str, label=_('Copy'), done=_('Copied')):
    return format_html('<button type="button" style="{}" data-copy="{}" data-done="{}">{}</button>',
                       BUTTON_STYLE, text, done, label)


def link_button(url: str, label):
    return format_html('<a href="{}" style="{}">{}</a>', url, BUTTON_STYLE, label)


def mailto(email) -> str:
    return (f'mailto:{quote(email.to[0])}?subject={quote(email.subject)}&body={quote(email.body)}'
            if email.to else '')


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
            return queryset.filter(Q(agreement__isnull=True) | Q(agreement__status=AgreementStatus.NOT_SENT))
        if value in status:
            return queryset.filter(agreement__status__in=status[value])
        if value == 'to_review':
            return queryset.filter(agreement__to_review=True)
        if value == 'no_address':
            return queryset.filter(Q(agreement__send_to='') | Q(agreement__isnull=True, email=''))
        return queryset


VIEW_AGREEMENTS = 'radio_crestin.view_agreement'
CHANGE_AGREEMENTS = 'radio_crestin.change_agreement'


class StationUpdateEmailsMixin:
    """For StationsAdmin: list_display 'update_email_display', readonly 'update_page_display', the actions.

    The links open the stations' pages and the emails speak for us, so they follow the Agreement permissions,
    not the station's: seeing them needs "view agreement", sending them "change agreement" too."""

    @property
    def media(self):
        return super().media + forms.Media(js=[BUTTONS_JS])

    def has_send_update_email_permission(self, request, obj=None):
        return self.has_change_permission(request) and request.user.has_perm(CHANGE_AGREEMENTS)

    def get_list_display(self, request):
        shown = super().get_list_display(request)
        return shown if request.user.has_perm(VIEW_AGREEMENTS) else [f for f in shown if f != 'update_email_display']

    def column_choice(self, request):
        """The admin theme's column chooser offers the column only to those who may see it."""
        rows = super().column_choice(request)
        return rows if request.user.has_perm(VIEW_AGREEMENTS) else [r for r in rows if r[0] != 'update_email_display']

    def get_list_filter(self, request):
        filters = super().get_list_filter(request)
        return filters if request.user.has_perm(VIEW_AGREEMENTS) else [f for f in filters if f is not UpdateEmailFilter]

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if request.user.has_perm(VIEW_AGREEMENTS):
            return fieldsets
        return [(name, {**options, 'fields': [f for f in options['fields'] if f != 'update_page_display']})
                for name, options in fieldsets]

    def _update_email_url(self, station_id: int) -> str:
        return reverse('admin:radio_crestin_stations_update_email', args=(station_id,))

    @admin.display(description=_('Update email'))
    def update_email_display(self, obj):
        agreement = getattr(obj, 'agreement', None)
        state = badge('#6b7280', _('Not sent')) if agreement is None else format_html(
            '<a href="{}">{}</a>', reverse('admin:radio_crestin_agreement_change', args=(agreement.pk,)),
            status_badge(agreement.status, agreement.get_status_display()),
        )
        review = badge('#7c3aed', _('To review')) if agreement and agreement.to_review else ''
        return format_html('<div style="display:flex;gap:6px;align-items:center">{}{}{}</div>', state, review,
                           link_button(self._update_email_url(obj.pk), _('Email')))

    @admin.display(description=_('Update page'))
    def update_page_display(self, obj):
        """The station's secret update link, to copy (the update email sends it)."""
        if not obj or not obj.pk:
            return '-'
        agreement = Agreement.objects.filter(station=obj).first()
        if agreement is None:
            return format_html('{} {}', _('No link yet.'), link_button(self._update_email_url(obj.pk),
                                                                         _('Create it')))
        url = terms.page_url(agreement)
        return format_html(
            '<div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center">'
            '<a href="{0}" target="_blank" rel="noopener noreferrer" style="word-break:break-all">{0}</a>'
            '{1}{2}{3}</div>',
            url, copy_button(url, _('Copy link')), link_button(self._update_email_url(obj.pk), _('Email')),
            status_badge(agreement.status, agreement.get_status_display()),
        )

    # The station's email ------------------------------------------------------------------------------

    # Its page shows the email; it creates the station's agreement once if missing, and sends nothing on GET.
    @shows_own_page
    @unfold.decorators.action(description=_('Update email'), permissions=['send_update_email'])
    def update_email(self, request, object_id):
        """The station's update email, ready to send, to open in a mail app or to copy; creates its link."""
        if not self.has_send_update_email_permission(request):
            raise PermissionDenied
        station = get_object_or_404(Stations, pk=object_id)
        agreement = agreements.for_station(station)
        back = self._back_url(request)
        to = request.POST.get('to', agreement.send_to).strip().lower()
        error = ''
        if request.method == 'POST':
            if not agreements.is_email(to):
                error = _('Write a valid email address.')
            elif request.POST.get('do') == 'send':
                agreements.address_to([agreement], to)
                send_agreement_request.delay(agreement.pk)
                messages.success(request, _('The email to %(to)s is on its way.') % {'to': to})
                return redirect(back)
            elif request.POST.get('do') == 'mark_sent':
                agreements.address_to([agreement], to)
                agreements.mark_sent(agreement)
                messages.success(request, _('Counted as sent to %(to)s.') % {'to': to})
                return redirect(back)
        email = agreement_emails.request_email(agreement, to)
        return TemplateResponse(request, 'admin/radio_crestin/stations/update_email.html', {
            **self.admin_site.each_context(request),
            'opts': self.model._meta,
            'title': _('Update email for %(name)s') % {'name': station.title},
            'agreement': agreement,
            'status': status_badge(agreement.status, agreement.get_status_display()),
            'last_sent': _utc(agreement.last_sent_at),
            'page_url': terms.page_url(agreement),
            'copy_link': copy_button(terms.page_url(agreement), _('Copy link')),
            'copy_subject': copy_button(email.subject, _('Copy subject')),
            'copy_body': copy_button(email.body, _('Copy text')),
            'email': email,
            'to': to,
            'mailto': mailto(email),
            'error': error,
            'back': back,
        })

    def _back_url(self, request) -> str:
        """Back where the admin came from (the filtered list), else the stations list."""
        candidate = request.POST.get('back') or request.GET.get('next') or request.META.get('HTTP_REFERER', '')
        if candidate and url_has_allowed_host_and_scheme(candidate, {request.get_host()}, request.is_secure()):
            return candidate
        return reverse('admin:radio_crestin_stations_changelist')

    # Several stations ---------------------------------------------------------------------------------

    @admin.action(description=_('Send the update email (one per station)'), permissions=['send_update_email'])
    def send_update_emails(self, request, queryset):
        if not self.has_send_update_email_permission(request):
            raise PermissionDenied
        stations = list(queryset.order_by('title'))
        chosen = [agreements.for_station(station) for station in stations]
        with_address = [a for a in chosen if a.send_to]
        without_address = [a for a in chosen if not a.send_to]
        if request.POST.get('confirm') != 'yes':
            return TemplateResponse(request, 'admin/radio_crestin/agreement/send_confirmation.html', {
                **self.admin_site.each_context(request),
                'opts': self.model._meta,
                'title': _('Send the update email'),
                'with_address': with_address,
                'without_address': without_address,
                'preview': agreement_emails.request_email(with_address[0]) if with_address else None,
                'selected_ids': [station.pk for station in stations],
                'action_name': 'send_update_emails',
                'cancel_url': reverse('admin:radio_crestin_stations_changelist'),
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

    @admin.action(description=_('Send one email with the links of the selected stations'),
                  permissions=['send_update_email'])
    def send_update_emails_together(self, request, queryset):
        if not self.has_send_update_email_permission(request):
            raise PermissionDenied
        stations = list(queryset.order_by('title'))
        chosen = [agreements.for_station(station) for station in stations]
        addresses = list(dict.fromkeys(a.send_to for a in chosen if a.send_to))
        to = request.POST.get('to', addresses[0] if addresses else '').strip().lower()
        error = ''
        if request.POST.get('confirm') == 'yes':
            if agreements.is_email(to):
                agreements.address_to(chosen, to)
                send_agreement_requests_together.delay([a.pk for a in chosen], to)
                messages.success(request, _('One email with %(count)d links is on its way to %(to)s.') %
                                 {'count': len(chosen), 'to': to})
                return None
            error = _('Write a valid email address.')
        return TemplateResponse(request, 'admin/radio_crestin/stations/send_together.html', {
            **self.admin_site.each_context(request),
            'opts': self.model._meta,
            'title': _('One email for %(count)d stations') % {'count': len(chosen)},
            'chosen': chosen,
            'addresses': addresses,
            'to': to,
            'error': error,
            'preview': agreement_emails.joint_request_email(chosen, to),
            'selected_ids': [station.pk for station in stations],
            'action_name': 'send_update_emails_together',
            'cancel_url': reverse('admin:radio_crestin_stations_changelist'),
        })
