"""The update emails, shared by the station owners' admin and the stations list: an owner's email ready to send
or copy (one link for all its stations), sending it to several owners, and the buttons they use.

They speak for us and open the owners' pages, so they follow the Agreement permissions: seeing them needs "view
agreement", sending them "change agreement" too."""
from urllib.parse import quote

from django.contrib import messages
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.html import format_html
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext_lazy as _

from ..models import Agreement, StationOwner
from ..services import agreement_emails, agreement_terms as terms, agreements
from ..tasks.agreement_emails import send_agreement_request
from .agreements import _utc, page_header, status_badge

VIEW_AGREEMENTS = 'radio_crestin.view_agreement'
CHANGE_AGREEMENTS = 'radio_crestin.change_agreement'


def copy_button(text: str, label=_('Copy'), done=_('Copied')):
    """The admin theme copies a [data-copy] button's text and shows data-copied for two seconds."""
    return format_html('<button type="button" class="el-btn el-btn-sm" data-copy="{}" data-copied="{}">{}</button>',
                       text, done, label)


def link_button(url: str, label):
    return format_html('<a class="el-btn el-btn-sm" href="{}">{}</a>', url, label)


def mailto(email) -> str:
    return (f'mailto:{quote(email.to[0])}?subject={quote(email.subject)}&body={quote(email.body)}'
            if email.to else '')


def can_view(request) -> bool:
    return request.user.has_perm(VIEW_AGREEMENTS)


def can_send(request) -> bool:
    return request.user.has_perm(CHANGE_AGREEMENTS)


def update_email_url(owner: StationOwner, back: str = '') -> str:
    url = reverse('admin:radio_crestin_stationowner_update_email', args=(owner.pk,))
    return f'{url}?next={quote(back)}' if back else url


def update_page(owner: StationOwner | None, back: str = ''):
    """The owner's update link to copy, its state, its Email button and the changes to review."""
    agreement = Agreement.objects.filter(owner=owner).first() if owner else None
    if agreement is None:
        return format_html('{} {}', _('No link yet.'), link_button(update_email_url(owner, back), _('Create it'))) \
            if owner else '-'
    url = terms.page_url(agreement)
    review = link_button(reverse('admin:radio_crestin_agreement_review_changes', args=(agreement.pk,)),
                         _('Review changes')) if agreement.to_review else ''
    sent = _('Sent %(count)d times, last on %(when)s.') % {
        'count': agreement.sent_count, 'when': _utc(agreement.last_sent_at)} if agreement.sent_count else ''
    return format_html(
        '<div class="flex flex-wrap items-center gap-2">'
        '<span class="el-mono wrap-anywhere">{0}</span>'
        '{1}{2}<a href="{3}">{4}</a>{5}<span class="text-text-3">{6}</span></div>',
        url, copy_button(url, _('Copy link')), link_button(update_email_url(owner, back), _('Email')),
        reverse('admin:radio_crestin_agreement_change', args=(agreement.pk,)),
        status_badge(agreement.status, agreement.get_status_display()), review, sent,
    )


def back_url(request, default: str) -> str:
    """Back where the admin came from (the filtered list, the station), else `default`."""
    candidate = request.POST.get('back') or request.GET.get('next') or request.META.get('HTTP_REFERER', '')
    if candidate and url_has_allowed_host_and_scheme(candidate, {request.get_host()}, request.is_secure()):
        return candidate
    return default


def update_email_page(model_admin, request, owner: StationOwner, back: str):
    """The owner's update email, ready to send, to open in a mail app or to copy; creates its link. Sending it
    counts for the owner, so for every one of its stations."""
    agreement = agreements.for_owner(owner)
    to = request.POST.get('to', owner.email).strip().lower()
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
    title = _('Update email for %(name)s') % {'name': owner.name}
    return TemplateResponse(request, 'admin/radio_crestin/stationowner/update_email.html', {
        **model_admin.admin_site.each_context(request),
        'opts': StationOwner._meta,
        'title': title,
        'ui_page': page_header(model_admin, request, title, summary=_(
            'One email for all its stations, with its link to the partner portal: the owner sets a password, accepts '
            'the terms and checks its stations there.')),
        'owner': owner,
        'stations': agreements.stations_of(agreement),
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


def send_to_owners(model_admin, request, owners: list[StationOwner], **kwargs):
    """One email per owner, with all its stations."""
    chosen = [agreements.for_owner(owner) for owner in dict.fromkeys(owners)]
    return send_requests(model_admin, request, chosen, **kwargs)


def send_requests(model_admin, request, chosen: list[Agreement], *, action_name: str, selected_ids: list,
                  cancel_url: str):
    """Asks first, then queues one email per agreement (an owner's lists all its stations), about 30 a minute."""
    with_address = [a for a in chosen if agreements.recipient(a)]
    without_address = [a for a in chosen if not agreements.recipient(a)]
    if request.POST.get('confirm') != 'yes':
        for agreement in chosen:
            agreement.station_titles = [station.title for station in agreements.stations_of(agreement)]
            agreement.recipient = agreements.recipient(agreement)
        return TemplateResponse(request, 'admin/radio_crestin/agreement/send_confirmation.html', {
            **model_admin.admin_site.each_context(request),
            'opts': model_admin.model._meta,
            'title': _('Send the update email'),
            'ui_page': page_header(model_admin, request, _('Send the update email?')),
            'with_address': with_address,
            'without_address': without_address,
            'preview': agreement_emails.request_email(with_address[0]) if with_address else None,
            'selected_ids': selected_ids,
            'action_name': action_name,
            'cancel_url': cancel_url,
        })
    for agreement in with_address:
        send_agreement_request.delay(agreement.pk)
    if len(with_address) == 1:
        messages.success(request, _('The email to %(email)s is on its way.') %
                         {'email': agreements.recipient(with_address[0])})
    elif with_address:
        messages.success(request, _('%(count)d emails are on their way (about 30 a minute).') %
                         {'count': len(with_address)})
    if without_address:
        messages.warning(request, _('Not sent, no email address: %(names)s') %
                         {'names': ', '.join(str(a) for a in without_address)})
    return None
