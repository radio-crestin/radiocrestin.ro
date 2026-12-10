import unfold.decorators
from django.contrib import admin, messages
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.html import format_html, format_html_join
from django.utils.translation import gettext_lazy as _
from unfold.enums import ActionVariant

from superapp.apps.admin_portal.post_actions import shows_own_page
from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from ..models import CLOSED_STATUSES, ContactKind, ContactMessage, ContactStatus
from ..services import contact_drafts, contact_form

ANSWER_LABELS = {
    'station_name': _('Station name'),
    'website': _('Website'),
    'listen_url': _('Where to listen'),
    'description': _('Description'),
    'denomination': _('Denomination'),
    'denomination_other': _('Denomination (other)'),
    'mission': _('Mission'),
    'station_email': _('Station email'),
    'facebook_url': _('Facebook'),
    'note': _('Note'),
    'about': _('About'),
    'station_slug': _('Station'),
    'title': _('Title'),
    'summary': _('Card text'),
    'details': _('Page text'),
    'link': _('Link'),
    'starts_on': _('Starts on'),
    'ends_on': _('Ends on'),
    'problem': _('Problem'),
    'suggestion_type': _('Suggestion type'),
    'area': _('Where'),
}
LINK_ANSWERS = {'website', 'listen_url', 'facebook_url', 'link'}


def new_messages_badge(request):
    """Sidebar badge: how many messages are open, as the list shows by default.

    Unfold always draws the badge, so None would read "NONE"; 0 reads 0. Unfold reads a badge twice a page
    (a lazy value, evaluated each time): it is counted once per request.
    """
    counted = getattr(request, '_open_messages_badge', None)
    if counted is None:
        counted = str(ContactMessage.objects.exclude(status__in=CLOSED_STATUSES).count())
        if request is not None:
            request._open_messages_badge = counted
    return counted


def _answer_rows(message):
    """(label, html) per answer, in the order the form asks them; choice codes read as words."""
    specs = {spec.name: spec for spec in contact_form.FIELDS.get(message.kind, ())}
    order = list(specs)
    names = sorted(message.details, key=lambda name: order.index(name) if name in order else len(order))
    rows = []
    for name in names:
        value = message.details[name]
        if name in specs and specs[name].type == 'choice':
            value = str(value).replace('_', ' ').capitalize()
        rows.append((ANSWER_LABELS.get(name, name), _answer_html(name, value)))
    return rows


def _answer_html(name, value):
    if name in LINK_ANSWERS:
        # Only http(s) links are accepted by the form, so they are safe to link.
        return format_html('<a href="{0}" target="_blank" rel="noopener noreferrer">{0}</a>', value)
    return format_html('<span style="white-space:pre-wrap">{}</span>', value)


class StatusFilter(admin.SimpleListFilter):
    """Shows only open messages (New, In progress) until another status or "All" is picked."""

    title = _('Status')
    parameter_name = 'status'
    ALL = 'all'

    def lookups(self, request, model_admin):
        return [(self.ALL, _('All')), *ContactStatus.choices]

    def queryset(self, request, queryset):
        if self.value() is None:
            return queryset.exclude(status__in=CLOSED_STATUSES)
        if self.value() == self.ALL:
            return queryset
        return queryset.filter(status=self.value())

    def choices(self, changelist):
        yield {
            'selected': self.value() is None,
            'query_string': changelist.get_query_string(remove=[self.parameter_name]),
            'display': _('Open'),
        }
        for value, label in self.lookup_choices:
            yield {
                'selected': self.value() == value,
                'query_string': changelist.get_query_string({self.parameter_name: value}),
                'display': label,
            }


def _status_switch(request):
    """The Open | All links above the list, keeping the other filters."""
    status = request.GET.get(StatusFilter.parameter_name)

    def url(value):
        query = request.GET.copy()
        query.pop('p', None)
        query.pop(StatusFilter.parameter_name, None)
        if value:
            query[StatusFilter.parameter_name] = value
        return '?' + query.urlencode()

    return [
        {'label': _('Open'), 'url': url(None), 'selected': status is None,
         'count': ContactMessage.objects.exclude(status__in=CLOSED_STATUSES).count()},
        {'label': _('All'), 'url': url(StatusFilter.ALL), 'selected': status == StatusFilter.ALL,
         'count': ContactMessage.objects.count()},
    ]


@admin.register(ContactMessage, site=superapp_admin_site)
class ContactMessageAdmin(SuperAppModelAdmin):
    list_display = ['subject', 'kind', 'status', 'name', 'email', 'source', 'created_at']
    list_filter = ['kind', StatusFilter, 'source']
    search_fields = ['subject', 'name', 'email', 'message']
    date_hierarchy = 'created_at'
    actions = ['mark_done', 'mark_rejected', 'mark_spam']
    list_before_template = 'admin/radio_crestin/contactmessage/list_before.html'
    actions_detail = ['create_draft_station', 'create_draft_announcement']
    fieldsets = [
        (None, {'fields': ['status', 'conversation_display', 'admin_notes', 'drafts_display']}),
        (_('Message'), {'fields': ['kind', 'station_owner', 'name', 'email', 'phone', 'message', 'answers_display',
                                   'images_display']}),
        (_('Sent from'), {'fields': [
            'source', 'platform', 'app_version', 'device_id', 'ip', 'country', 'user_agent', 'created_at',
        ]}),
    ]
    readonly_fields = [
        'conversation_display', 'drafts_display', 'kind', 'station_owner', 'name', 'email', 'phone', 'message',
        'answers_display',
        'images_display',
        'source', 'platform', 'app_version', 'device_id', 'ip', 'country', 'user_agent', 'created_at',
    ]

    def has_add_permission(self, request):
        return False

    def changelist_view(self, request, extra_context=None):
        return super().changelist_view(request, {**(extra_context or {}), 'status_switch': _status_switch(request)})

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('created_station', 'created_announcement')

    def change_view(self, request, object_id, form_url='', extra_context=None):
        # Opening a new message moves it to "In progress".
        ContactMessage.objects.filter(pk=object_id, status=ContactStatus.NEW).update(status=ContactStatus.IN_PROGRESS)
        return super().change_view(request, object_id, form_url, extra_context)

    @admin.display(description=_('Answers'))
    def answers_display(self, obj):
        rows = _answer_rows(obj)
        if not rows:
            return '-'
        return format_html(
            '<table>{}</table>',
            format_html_join('', '<tr><th style="padding-right:1rem;text-align:left">{}</th><td>{}</td></tr>', rows),
        )

    @admin.display(description=_('Images'))
    def images_display(self, obj):
        images = list(obj.images.all())
        if not images:
            return '-'
        return format_html_join(
            '', '<a href="{0}" target="_blank" rel="noopener noreferrer" title="{1}">'
                '<img src="{0}" style="max-height:160px;margin:0 .5rem .5rem 0;border-radius:6px"></a>',
            ((image.image.url, image.get_role_display()) for image in images),
        )

    @admin.display(description=_('Reply'))
    def conversation_display(self, obj):
        if not obj.email_thread_id:
            return _('Not in the inbox yet: replies go to %(email)s from your own mail.') % {'email': obj.email}
        url = reverse('admin:email_thread_change', args=(obj.email_thread_id,))
        return format_html('<a href="{}">{}</a>', url, _('Open the conversation in the inbox to reply'))

    @admin.display(description=_('Created from this message'))
    def drafts_display(self, obj):
        links = []
        if obj.created_station_id:
            links.append((reverse('admin:radio_crestin_stations_change', args=(obj.created_station_id,)),
                          _('Station: %s') % obj.created_station))
        if obj.created_announcement_id:
            links.append((reverse('admin:radio_crestin_announcement_change', args=(obj.created_announcement_id,)),
                          _('Announcement: %s') % obj.created_announcement))
        return format_html_join(' · ', '<a href="{}">{}</a>', links) if links else '-'

    @admin.action(description=_('Mark as done'))
    def mark_done(self, request, queryset):
        queryset.update(status=ContactStatus.DONE)

    @admin.action(description=_('Mark as not accepted'))
    def mark_rejected(self, request, queryset):
        queryset.update(status=ContactStatus.REJECTED)

    @admin.action(description=_('Mark as spam'))
    def mark_spam(self, request, queryset):
        queryset.update(status=ContactStatus.SPAM)

    def _is_kind(self, object_id, kind) -> bool:
        return ContactMessage.objects.filter(pk=object_id, kind=kind).exists()

    def has_create_draft_station_permission(self, request, object_id=None):
        return (request.user.has_perm('radio_crestin.add_stations')
                and (object_id is None or self._is_kind(object_id, ContactKind.STATION)))

    def has_create_draft_announcement_permission(self, request, object_id=None):
        return (request.user.has_perm('radio_crestin.add_announcement')
                and (object_id is None or self._is_kind(object_id, ContactKind.ANNOUNCEMENT)))

    def _draft_action(self, request, object_id, *, build, title, explanation, done, open_url_name):
        """GET asks to confirm; only the POST (CSRF-checked) creates the draft."""
        message = get_object_or_404(ContactMessage, pk=object_id)
        change_url = reverse('admin:radio_crestin_contactmessage_change', args=(object_id,))
        if request.method != 'POST':
            return TemplateResponse(request, 'admin/radio_crestin/contactmessage/create_draft_confirmation.html', {
                **self.admin_site.each_context(request), 'opts': self.model._meta,
                'title': title, 'explanation': explanation, 'message': message, 'change_url': change_url,
            })
        try:
            draft = build(message)
        except contact_drafts.DraftError as error:
            messages.error(request, str(error))
            return redirect(change_url)
        messages.success(request, done)
        return redirect(reverse(open_url_name, args=(draft.pk,)))

    @shows_own_page
    @unfold.decorators.action(
        description=_('Create draft station'), icon='radio', variant=ActionVariant.PRIMARY,
        permissions=['create_draft_station'],
    )
    def create_draft_station(self, request, object_id):
        return self._draft_action(
            request, object_id, build=contact_drafts.create_station,
            title=_('Create draft station'),
            explanation=_('Creates a disabled, private station from these answers, with the logo if one was sent. '
                          'Nobody sees it until you enable it.'),
            done=_('Draft station created: disabled and private. Check the stream link, logo and details, then enable it.'),
            open_url_name='admin:radio_crestin_stations_change',
        )

    @shows_own_page
    @unfold.decorators.action(
        description=_('Create draft announcement'), icon='campaign', variant=ActionVariant.PRIMARY,
        permissions=['create_draft_announcement'],
    )
    def create_draft_announcement(self, request, object_id):
        return self._draft_action(
            request, object_id, build=contact_drafts.create_announcement,
            title=_('Create draft announcement'),
            explanation=_('Creates an announcement in Draft status from these answers, with the images if any were '
                          'sent. Nobody sees it until you set it to Active.'),
            done=_('Draft announcement created. Review the text, category and dates, then set it to Active.'),
            open_url_name='admin:radio_crestin_announcement_change',
        )
