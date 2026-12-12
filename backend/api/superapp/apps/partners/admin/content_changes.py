"""Staff's "Content to approve" (under Partners): every article and announcement a station owner sent, the ones
waiting first. A version's page shows what it changes, field by field (what listeners see now, and what was sent; a
new one: every field), and "Approve" or "Reject" (with the reason the owner reads); either emails the owner
(services/content_changes.py). Versions are never edited here: staff change the article or announcement itself in
its own admin, linked from the page."""
from django import forms
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.urls import path, reverse
from django.utils.html import format_html, format_html_join, linebreaks
from django.utils.safestring import mark_safe
from django.utils.translation import gettext, gettext_lazy as _
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui import record_views
from superapp.apps.admin_portal.ui.pages import DetailCard, DetailRow
from superapp.apps.admin_portal.ui.record import time_html
from superapp.apps.admin_portal.ui.record_actions import ObjectAction
from superapp.apps.radio_crestin.models import Stations

from ..models import ContentAction, ContentChange, ContentChangeStatus, ContentKind
from ..services import content_changes
from .partner_content import FIELD_WORDS

STATUS_LABELS = {ContentChangeStatus.PENDING: 'warning', ContentChangeStatus.APPROVED: 'success',
                 ContentChangeStatus.REJECTED: 'danger', ContentChangeStatus.REPLACED: ''}
LONG_TEXT = ('description', 'body_markdown')


class RejectForm(forms.Form):
    reason = forms.CharField(
        label=_('Reason'), widget=forms.Textarea(attrs={'rows': 4, 'class': 'el-textarea'}), max_length=1000,
        help_text=_("The owner reads it in the admin and in the email. Say what to change."))


@admin.register(ContentChange, site=superapp_admin_site)
class ContentChangeAdmin(SuperAppModelAdmin):
    list_display = ('title_cell', 'kind', 'action', 'owner', 'status_badge', 'created_at')
    list_filter = ('kind', 'action', 'status')
    list_select_related = ('owner', 'post__station', 'announcement')
    search_fields = ('owner__name', 'post__title', 'announcement__title')
    ordering = ('-created_at', '-pk')
    ui_status_column = 'status_badge'
    ui_edit_action = False
    ui_default_view = 'pending'
    ui_views = (
        (_('Waiting'), {'status__exact': ContentChangeStatus.PENDING}, {'key': 'pending'}),
        (_('Approved'), {'status__exact': ContentChangeStatus.APPROVED}, {'key': 'approved'}),
        (_('Not approved'), {'status__exact': ContentChangeStatus.REJECTED}, {'key': 'rejected'}),
    )
    ui_summary = _("Articles and announcements station owners sent. Listeners see them only once approved; the "
                   "owner gets an email either way.")
    ui_empty_text = _("Station owners' articles and announcements appear here when they send them from the admin.")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_ui_search_placeholder(self, request):
        return _('Search by title or owner')

    @display(description=_('Title'))
    def title_cell(self, obj):
        return obj.data.get('title') or str(obj.target)

    @display(description=_('Status'), label=STATUS_LABELS)
    def status_badge(self, obj):
        return obj.status, obj.get_status_display()

    # The record page --------------------------------------------------------------------------------------------

    def get_ui_detail_title(self, request, obj):
        return self.title_cell(obj)

    def ui_record_context(self, request, obj, context):
        """No module of the raw fields (with a pencil): a version is never edited; the changes' table and the rail say
        it all."""
        found = super().ui_record_context(request, obj, context)
        found.update(ui_main_modules=[])
        return found

    def get_ui_detail_facts(self, request, obj):
        return [DetailRow(_('Station owner'), self._link('radio_crestin_stationowner', obj.owner_id, obj.owner.name)),
                DetailRow(_('Sent'), time_html(obj.created_at))]

    def get_ui_details(self, request, obj):
        rows = [DetailRow(_('Content'), obj.get_kind_display()), DetailRow(_('Request'), obj.get_action_display()),
                DetailRow(self._target_label(obj), self._target_link(obj)),
                DetailRow(_('Sent by'), obj.submitted_by.email if obj.submitted_by_id else None)]
        if obj.decided_at:
            rows += [DetailRow(_('Decided by'), obj.decided_by.email if obj.decided_by_id else None),
                     DetailRow(_('Decided at'), time_html(obj.decided_at))]
        if obj.reason:
            rows.append(DetailRow(_('Reason'), obj.reason))
        return rows

    def get_ui_cards(self, request, obj):
        """What it changes: each field, before and after; a new one's fields as sent."""
        new = obj.action == ContentAction.CREATE
        fields = content_changes.changed_fields(obj)
        if new:
            head = format_html('<tr><th scope="col">{}</th><th scope="col">{}</th></tr>', _('Field'), _('Sent'))
            body = format_html_join('', '<tr><th scope="row">{}</th><td>{}</td></tr>', (
                (FIELD_WORDS[name], self._value(obj, name, obj.data)) for name in fields))
        else:
            head = format_html('<tr><th scope="col">{}</th><th scope="col">{}</th><th scope="col">{}</th></tr>',
                               _('Field'), _('Listeners see now') if obj.is_pending else _('Before'), _('Sent'))
            body = format_html_join('', '<tr><th scope="row">{}</th><td>{}</td><td>{}</td></tr>', (
                (FIELD_WORDS[name], self._value(obj, name, obj.before), self._value(obj, name, obj.data))
                for name in fields))
        html = format_html('<section class="el-card"><div class="el-card-head"><h2>{}</h2></div><div class="el-dt-scroll">'
                           '<table class="el-dt el-dt-mini"><thead>{}</thead><tbody>{}</tbody></table></div></section>',
                           _('New') if new else _('Changes'), head, body)
        return [DetailCard(html), *super().get_ui_cards(request, obj)]

    def _value(self, obj, name, data):
        value = content_changes.readable(obj.kind, {name: data.get(name)}).get(name)
        if name == 'stations':
            return ', '.join(Stations.objects.filter(pk__in=value or ()).order_by('title')
                             .values_list('title', flat=True)) or '—'
        if hasattr(value, 'tzinfo'):
            return time_html(value)
        if name in LONG_TEXT and value:
            return mark_safe(linebreaks(value, autoescape=True))  # the text escaped, its paragraphs kept
        return value or '—'

    @staticmethod
    def _link(url_name, pk, text):
        return format_html('<a class="el-link" href="{}">{}</a>', reverse(f'admin:{url_name}_change', args=(pk,)),
                           text)

    @staticmethod
    def _target_label(obj):
        return _('Article') if obj.kind == ContentKind.POST else _('Announcement')

    def _target_link(self, obj):
        if obj.kind == ContentKind.POST:
            return self._link('radio_crestin_posts', obj.post_id, f'{obj.post.title} · {obj.post.station.title}')
        return self._link('radio_crestin_announcement', obj.announcement_id, obj.announcement.title)

    def get_object_actions(self, request, obj):
        actions = []
        if obj.is_pending and self.has_change_permission(request, obj):
            actions += [
                ObjectAction(_('Approve'), self._url('approve', obj), kind='primary', container='dialog', size='sm',
                             icon='check'),
                # A header button beside Approve (a danger one would go to the menu): the two answers side by side.
                ObjectAction(_('Reject'), self._url('reject', obj), container='dialog', icon='close'),
            ]
        return actions + super().get_object_actions(request, obj)

    def get_urls(self):
        return [
            path('<path:object_id>/approve/', self.admin_site.admin_view(self.approve_view),
                 name='partners_contentchange_approve'),
            path('<path:object_id>/reject/', self.admin_site.admin_view(self.reject_view),
                 name='partners_contentchange_reject'),
        ] + super().get_urls()

    @staticmethod
    def _url(name, obj):
        return reverse(f'admin:partners_contentchange_{name}', args=(obj.pk,))

    def _pending_or_403(self, request, object_id):
        change = record_views.record_or_404(self, request, object_id)
        if not self.has_change_permission(request, change):
            raise PermissionDenied
        return change

    def approve_view(self, request, object_id):
        """"Approve": listeners see it at once; the owner gets an email."""
        change = self._pending_or_403(request, object_id)
        form = forms.Form(request.POST if request.method == 'POST' else None)
        if request.method == 'POST' and form.is_valid():
            try:
                content_changes.approve(change, request.user)
            except content_changes.AlreadyDecided:
                form.add_error(None, gettext("Someone already decided on it, or the owner sent a newer version."))
            else:
                return record_views.saved_response(self, request, change, toast=gettext('Approved'))
        what = gettext('article') if change.kind == ContentKind.POST else gettext('announcement')
        return self._dialog(request, change, form, 'approve', gettext('Approve “%(title)s”?') % {
            'title': self.title_cell(change)}, gettext("Listeners see this %(what)s at once, and the owner gets an "
                                                       "email.") % {'what': what}, gettext('Approve'))

    def reject_view(self, request, object_id):
        """"Reject": listeners keep seeing what they saw; the owner gets an email with the reason."""
        change = self._pending_or_403(request, object_id)
        form = RejectForm(request.POST if request.method == 'POST' else None)
        if request.method == 'POST' and form.is_valid():
            try:
                content_changes.reject(change, request.user, form.cleaned_data['reason'])
            except content_changes.AlreadyDecided:
                form.add_error(None, gettext("Someone already decided on it, or the owner sent a newer version."))
            else:
                return record_views.saved_response(self, request, change, toast=gettext('Not approved'))
        return self._dialog(request, change, form, 'reject', gettext('Reject “%(title)s”?') % {
            'title': self.title_cell(change)}, gettext("Listeners keep seeing what they see now. The owner gets an "
                                                       "email with your reason."), gettext('Reject'), danger=True)

    def _dialog(self, request, change, form, name, title, notice, submit, danger=False):
        if not change.is_pending:
            form.add_error(None, gettext("Someone already decided on it, or the owner sent a newer version."))
        return record_views.dialog_response(request, {
            **self.admin_site.each_context(request), 'title': title, 'notice': notice, 'form': form,
            'url': self._url(name, change), 'cancel': reverse('admin:partners_contentchange_change', args=(change.pk,)),
            'submit': submit, 'danger': danger, 'opts': self.opts, 'original': change,
        })
