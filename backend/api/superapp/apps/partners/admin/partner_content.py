"""A station owner's "Articles" and "Announcements": what its stations publish, and the way to change it. Saving
never changes what listeners see: it sends the version for staff's approval (services/content_changes.py), and the
page says so until staff decide (and why, when they don't approve it). The admin's own add and edit dialogs do it:
`save_related` sends the version once the form is valid; a new one is kept hidden (an article) or a draft (an
announcement) until approved.

- Articles: its stations' articles, from their RSS feeds or written here. Its title, text and date change (a feed
  article's link is its key in the feed: shown, not changed); "Hide" takes one away at once, "Show again" brings
  back one listeners saw before. An approved version stands for good: the feed reader leaves it alone.
- Announcements: the owner's own, shown inside its stations only while one of them plays; a short form (title,
  text, a button, dates, which of its stations); "Stop" ends one at once. Staff keep the rest of an announcement's
  settings in their own admin.
"""
from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db.models import Exists, OuterRef, Q, Subquery
from django.shortcuts import get_object_or_404
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from django.utils.translation import gettext, gettext_lazy as _, pgettext_lazy
from unfold.decorators import display
from unfold.widgets import UnfoldAdminCheckboxSelectMultipleWidget, UnfoldAdminTextInputWidget

from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.templatetags.ui import pill
from superapp.apps.admin_portal.ui import containers, record_views
from superapp.apps.admin_portal.ui.pages import DetailCard, DetailRow, NextStep, QuickFilter
from superapp.apps.admin_portal.ui.record import time_html
from superapp.apps.admin_portal.ui.record_actions import ObjectAction
from superapp.apps.radio_crestin.models import AnnouncementStatus, HiddenBy, PostSource, Stations

from ..access import account_for, owner_for
from ..models import ContentAction, ContentChange, ContentChangeStatus, PartnerAnnouncement, PartnerPost
from ..partner_admin import PartnerModelAdmin
from ..services import content_changes
from ..views import announcements
from .partner_reviews import StationFilter

PENDING, REJECTED, HIDDEN, TEAM_HIDDEN, SHOWN, DRAFT, SCHEDULED, ENDED = (
    'pending', 'rejected', 'hidden', 'team_hidden', 'shown', 'draft', 'scheduled', 'ended')
STATE_LABELS = {PENDING: 'warning', REJECTED: 'danger', HIDDEN: '', TEAM_HIDDEN: 'danger', SHOWN: 'success', DRAFT: '',
                SCHEDULED: 'info', ENDED: ''}
STATE_WORDS = {
    PENDING: _('Waiting for approval'), REJECTED: _('Not approved'), HIDDEN: _('Hidden'),
    TEAM_HIDDEN: _('Hidden by the team'),
    SHOWN: pgettext_lazy('visible to listeners', 'Shown'),
    DRAFT: _('Not shown'), SCHEDULED: _('Scheduled'), ENDED: _('Ended'),
}
SENT = _("We’ve received it. We’ll check it before listeners see it, and we’ll email you when we decide.")
NOTHING_CHANGED = _("Nothing changed, so there was nothing to send.")
TOO_MANY = _("You have %(count)d items waiting for approval. Please wait for our answer before sending more.")
FIELD_WORDS = {
    'title': _('Title'), 'description': _('Text'), 'link': _('Link'), 'published': _('Published'),
    'body_markdown': _('Text'), 'action_label': _('Button text'), 'action_url': _('Button link'),
    'starts_at': _('Starts'), 'ends_at': _('Ends'), 'stations': _('Stations'),
}


def own_stations(owner):
    return Stations.objects.filter(owner=owner, disabled=False).order_by('title') if owner else Stations.objects.none()


def with_change_status(queryset, field: str):
    """Each row with its newest version's status (`change_status`: waiting, approved, rejected; None: never sent)."""
    newest = (ContentChange.objects.filter(**{field: OuterRef('pk')}).exclude(status=ContentChangeStatus.REPLACED)
              .order_by('-created_at', '-pk').values('status')[:1])
    return queryset.annotate(change_status=Subquery(newest))


def pending_q(field: str):
    return Q(Exists(ContentChange.objects.filter(**{field: OuterRef('pk')}, status=ContentChangeStatus.PENDING)))


def owner_form(form_class, owner, obj, kind):
    """The admin's form for this owner: the version waiting fills it in (so the owner sees what it sent), and a new
    version is refused while MAX_PENDING wait already."""
    pending = content_changes.pending_for(obj) if obj is not None else None

    class OwnerForm(form_class):
        def __init__(self, *args, **kwargs):
            if pending is not None and pending.action == ContentAction.CHANGE:
                kwargs['initial'] = {**content_changes.readable(kind, pending.data), **(kwargs.get('initial') or {})}
            super().__init__(*args, **kwargs)

        def clean(self):
            cleaned = super().clean()
            count = content_changes.pending_count(owner) if owner is not None else 0
            if pending is None and count >= content_changes.MAX_PENDING:
                raise forms.ValidationError(TOO_MANY % {'count': count})
            return cleaned

    return OwnerForm


class SentForApprovalAdmin(PartnerModelAdmin):
    """A partner admin whose saves wait for approval: `save_related` sends the form's version (`values`); a new row is
    kept from listeners (`prepare`)."""

    partner_kind = 'station'
    partner_permissions = ('view', 'change', 'add')
    content_kind = ''
    ui_edit_action = True
    ui_add_container = 'dialog'
    ui_status_column = 'state_badge'

    def get_form(self, request, obj=None, change=False, **kwargs):
        # The base of the admin's form, so what the admin does to the form after (a locked station) stays.
        kwargs.setdefault('form', owner_form(self.form, owner_for(request), obj, self.content_kind))
        return super().get_form(request, obj, change=change, **kwargs)

    def values(self, request, obj, form) -> dict:
        """The version the form holds: its fields, and what stands for those it doesn't change (a feed article's
        link)."""
        found = {}
        for name in content_changes.fields_of(self.content_kind):
            if name in form.cleaned_data:
                found[name] = form.cleaned_data[name]
            elif name != 'stations':
                found[name] = getattr(obj, name)
        return found

    def prepare(self, request, obj, form):
        """A new row, before it is saved: kept from listeners until approved."""
        raise NotImplementedError

    def save_model(self, request, obj, form, change):
        if not change:  # a new row, hidden or a draft; a row listeners see changes only once approved
            self.prepare(request, obj, form)
            obj.save()

    def save_related(self, request, form, formsets, change):
        if not change:
            super().save_related(request, form, formsets, change)  # a draft's stations
        sent = content_changes.submit(owner_for(request), request.user, form.instance,
                                      self.values(request, form.instance, form))
        messages.success(request, str(SENT if sent is not None else NOTHING_CHANGED))

    def response_change(self, request, obj):
        if containers.container_of(request):  # the message above, not "Changes saved"
            return containers.saved()
        return super().response_change(request, obj)

    def log_change(self, request, obj, message):
        return super().log_change(request, obj, gettext('Sent for approval.'))

    # The record page --------------------------------------------------------------------------------------------

    def get_ui_detail_title(self, request, obj):
        return obj.title

    def ui_record_context(self, request, obj, context):
        """No "Details" rail: its ID and dates are staff's (as on the partner's other pages)."""
        found = super().ui_record_context(request, obj, context)
        found.update(ui_details_rows=[], ui_details_edit='')
        return found

    def get_ui_next_step(self, request, obj):
        """Waiting: what happens next; not approved: why (the version listeners see stays)."""
        change = content_changes.latest_for(obj)
        if change is None:
            return None
        if change.is_pending:
            return NextStep(_('Waiting for approval'), _("We’ll check what you sent before listeners see it, and email "
                                                         "you when we decide. You can still change it meanwhile."),
                            tone='info')
        if change.status == ContentChangeStatus.REJECTED:
            text = change.reason or _("We didn’t approve the latest version you sent.")
            more = _("Listeners still see the version approved before.") if change.action == ContentAction.CHANGE \
                else _("Listeners don’t see it. Change it and send it again.")
            return NextStep(_('Not approved'), format_html('{} {}', text, more), tone='warn')
        return None

    def get_ui_cards(self, request, obj):
        """The changes waiting, field by field, as the owner sent them (the page above shows what listeners see)."""
        change = content_changes.pending_for(obj)
        cards = list(super().get_ui_cards(request, obj))
        if change is None or change.action != ContentAction.CHANGE:
            return cards
        rows = format_html_join('', '<div class="flex flex-col gap-0.5 sm:contents"><dt>{}</dt><dd>{}</dd></div>', (
            (FIELD_WORDS[name], self._shown(change, name)) for name in content_changes.changed_fields(change)))
        html = format_html('<section class="el-card"><div class="el-card-head"><h2>{}</h2></div><div '
                           'class="el-card-body"><dl class="el-dl grid-cols-1 sm:grid-cols-[200px_minmax(0,1fr)]">{}'
                           '</dl></div></section>', _('Changes waiting for approval'), rows)
        return [DetailCard(html), *cards]

    def _shown(self, change, name):
        value = content_changes.readable(change.kind, {name: change.data.get(name)}).get(name)
        if name == 'stations':
            return ', '.join(own_stations(change.owner).filter(pk__in=value or ()).values_list('title', flat=True))
        if hasattr(value, 'tzinfo'):
            return time_html(value)
        return value or '—'

    def get_ui_detail_badges(self, request, obj):
        state = self.state(obj)
        return [(STATE_LABELS[state], STATE_WORDS[state])]

    @display(description=_('Status'), label=STATE_LABELS)
    def state_badge(self, obj):
        state = self.state(obj)
        return state, STATE_WORDS[state]

    def change_status(self, obj):
        """The newest version's status: annotated on the list, else read."""
        if hasattr(obj, 'change_status'):
            return obj.change_status
        change = content_changes.latest_for(obj)
        return change.status if change is not None else None

    def state(self, obj) -> str:
        raise NotImplementedError

    def one_of_its(self, request, object_id):
        """One of the owner's rows (another owner's is a 404)."""
        if not self.has_view_permission(request):
            raise PermissionDenied
        return get_object_or_404(self.get_queryset(request), pk=object_id)


# Articles ------------------------------------------------------------------------------------------------------------

@admin.register(PartnerPost, site=superapp_admin_site)
class PartnerPostAdmin(SentForApprovalAdmin):
    content_kind = 'post'
    fields = ('station', 'title', 'description', 'link', 'published')
    list_display = ('title_cell', 'station_name', 'published', 'state_badge')
    list_filter = (StationFilter,)
    list_select_related = ('station',)
    search_fields = ('title', 'description')
    ordering = ('-published', '-pk')
    ui_add_label = _('Add an article')
    ui_create_description = _("An article listeners see on your station's page, once approved")
    ui_empty_text = _("Articles appear here when we read your station's RSS feed, or when you add one.")
    ui_quick_filters = (
        QuickFilter('pending', _('Waiting for approval'), q=lambda: pending_q('post')),
        QuickFilter('hidden', _('Hidden'), q=Q(hidden=True)),
    )
    def partner_queryset(self, request, queryset):
        return with_change_status(queryset.filter(station__in=own_stations(owner_for(request))), 'post')

    def get_ui_search_placeholder(self, request):
        return _('Search by title or text')

    def get_ui_summary(self, request, cl=None):
        return _("Your stations' articles, from their RSS feeds or written here. We check every new article and "
                 "every change before listeners see it.")

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name in ('title', 'link'):
            kwargs['widget'] = UnfoldAdminTextInputWidget
        return super().formfield_for_dbfield(db_field, request, **kwargs)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'station':
            kwargs['queryset'] = own_stations(owner_for(request))
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_form(self, request, obj=None, change=False, **kwargs):
        form = super().get_form(request, obj, change=change, **kwargs)
        for name, field in form.base_fields.items():
            if name == 'link':
                field.help_text = _("The article's address on your website (https://…).")
        return form

    def get_fields(self, request, obj=None):
        """A saved article's station stays (the page's header names it; its staff page isn't the partner's)."""
        fields = super().get_fields(request, obj)
        return [name for name in fields if name != 'station'] if obj is not None else fields

    def get_readonly_fields(self, request, obj=None):
        readonly = list(super().get_readonly_fields(request, obj))
        if obj is not None and obj.source != PostSource.OWNER:
            readonly.append('link')  # the feed's key for it
        return readonly

    def get_changeform_initial_data(self, request):
        return {'published': timezone.now(), **super().get_changeform_initial_data(request)}

    def prepare(self, request, obj, form):
        content_changes.prepare_post(obj)

    def state(self, obj) -> str:
        status = self.change_status(obj)
        if obj.hidden and obj.hidden_by == HiddenBy.STAFF:
            return TEAM_HIDDEN  # whatever waits: the team's decision stands
        if status == ContentChangeStatus.PENDING:
            return PENDING
        if obj.hidden:
            return REJECTED if status == ContentChangeStatus.REJECTED and not content_changes.is_public(obj) \
                else HIDDEN
        return SHOWN

    @display(description=_('Article'), ordering='title')
    def title_cell(self, obj):
        return obj.title

    @display(description=_('Station'), ordering='station__title')
    def station_name(self, obj):
        return obj.station.title

    def get_ui_detail_facts(self, request, obj):
        return [DetailRow(_('Station'), obj.station.title), DetailRow(_('Published'), time_html(obj.published))]

    def get_object_actions(self, request, obj):
        actions = list(super().get_object_actions(request, obj))
        if content_changes.can_show_again(obj):
            actions.append(ObjectAction(_('Show again'), self._url('show', obj), container='dialog', size='sm',
                                        icon='eye'))
        elif not obj.hidden:
            actions.append(ObjectAction(_('Hide'), self._url('hide', obj), container='dialog', size='sm',
                                        icon='eyeoff', group=_('Visibility')))
        return actions

    def get_urls(self):
        return [
            path('<path:object_id>/hide/', self.admin_site.admin_view(self.hide_view),
                 name='partners_partnerpost_hide'),
            path('<path:object_id>/show/', self.admin_site.admin_view(self.show_view),
                 name='partners_partnerpost_show'),
        ] + super().get_urls()

    @staticmethod
    def _url(name, obj):
        return reverse(f'admin:partners_partnerpost_{name}', args=(obj.pk,))

    def hide_view(self, request, object_id):
        """"Hide": listeners stop seeing it at once (no approval: it only takes away)."""
        post = self.one_of_its(request, object_id)
        return self._visibility_dialog(
            request, post, 'hide', gettext('Hide “%(title)s”?') % {'title': post.title},
            gettext("Listeners stop seeing this article at once. You can show it again later."),
            gettext('Hide article'), content_changes.hide, gettext('Article hidden'), allowed=not post.hidden)

    def show_view(self, request, object_id):
        post = self.one_of_its(request, object_id)
        return self._visibility_dialog(
            request, post, 'show', gettext('Show “%(title)s” again?') % {'title': post.title},
            gettext("Listeners see this article again at once, as it was approved."),
            gettext('Show again'), content_changes.show_again, gettext('Article shown again'),
            allowed=content_changes.can_show_again(post))

    def _visibility_dialog(self, request, post, name, title, notice, submit, act, toast, allowed):
        if not allowed:
            raise PermissionDenied
        form = forms.Form(request.POST if request.method == 'POST' else None)
        if request.method == 'POST' and form.is_valid():
            act(post)
            return record_views.saved_response(self, request, post, toast=toast)
        return record_views.dialog_response(request, {
            **self.admin_site.each_context(request), 'title': title, 'notice': notice, 'form': form,
            'url': self._url(name, post), 'cancel': reverse('admin:partners_partnerpost_change', args=(post.pk,)),
            'submit': submit, 'opts': self.opts, 'original': post,
        })


# Announcements -------------------------------------------------------------------------------------------------------

class AnnouncementStationFilter(StationFilter):
    def queryset(self, request, queryset):
        value = self.value()
        return queryset.filter(stations__id=int(value)).distinct() if value and value.isdigit() else queryset


class PartnerAnnouncementForm(forms.ModelForm):
    """A short form: the button's text goes with its link, the end after the start."""

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('action_url') and not cleaned.get('action_label'):
            self.add_error('action_label', _('Write the button’s text, or leave its link empty.'))
        if cleaned.get('action_label') and not cleaned.get('action_url') and 'action_url' not in self.errors:
            self.add_error('action_url', _('Write the button’s link, or leave its text empty.'))
        starts, ends = cleaned.get('starts_at'), cleaned.get('ends_at')
        if starts and ends and ends <= starts:
            self.add_error('ends_at', _('The end must come after the start.'))
        return cleaned


@admin.register(PartnerAnnouncement, site=superapp_admin_site)
class PartnerAnnouncementAdmin(SentForApprovalAdmin):
    content_kind = 'announcement'
    form = PartnerAnnouncementForm
    fields = ('title', 'body_markdown', 'action_label', 'action_url', 'stations', 'starts_at', 'ends_at')
    list_display = ('title', 'stations_cell', 'starts_at', 'ends_at', 'state_badge')
    list_filter = (AnnouncementStationFilter,)
    search_fields = ('title', 'body_markdown')
    ordering = ('-starts_at', '-pk')
    ui_add_label = _('Add an announcement')
    ui_create_description = _('A message listeners see while one of your stations plays, once approved')
    ui_empty_text = _("Your announcements appear here. Listeners see each one while one of your stations plays, "
                      "once we approve it.")
    ui_quick_filters = (
        QuickFilter('pending', _('Waiting for approval'), q=lambda: pending_q('announcement')),
    )

    def partner_queryset(self, request, queryset):
        owner = owner_for(request)
        if owner is None:
            return queryset.none()
        return with_change_status(queryset.filter(owner=owner), 'announcement').prefetch_related('stations')

    def get_ui_search_placeholder(self, request):
        return _('Search by title or text')

    def get_ui_summary(self, request, cl=None):
        return _("Messages listeners see in the apps and on the website while one of your stations plays. We check "
                 "every new announcement and every change before listeners see it.")

    def get_ui_actions(self, request):
        """"Where do announcements appear?": a short explainer with how one looks, opened by itself on the first
        visit (views/announcements.py)."""
        return [*super().get_ui_actions(request), announcements.explainer_action(account_for(request))]

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        if db_field.name == 'stations':
            kwargs['queryset'] = own_stations(owner_for(request))
            kwargs['widget'] = UnfoldAdminCheckboxSelectMultipleWidget
        return super().formfield_for_manytomany(db_field, request, **kwargs)

    def get_form(self, request, obj=None, change=False, **kwargs):
        form = super().get_form(request, obj, change=change, **kwargs)
        words = {
            'body_markdown': (_('Text'), _("Bold: **text**, italic: *text*, a link: [text](https://…).")),
            'action_label': (_('Button text'), _('Optional, with the link below: “Listen to the show”.')),
            'action_url': (_('Button link'), _('Optional: where the button leads (https://…).')),
            'stations': (_('Stations'), _('Listeners see it while one of these stations plays.')),
            'starts_at': (_('Starts'), ''),
            'ends_at': (_('Ends'), _('Optional: empty, it shows until you stop it.')),
        }
        for name, (label, hint) in words.items():
            if name in form.base_fields:
                form.base_fields[name].label, form.base_fields[name].help_text = label, hint
        if 'stations' in form.base_fields:
            form.base_fields['stations'].required = True
        return form

    def get_changeform_initial_data(self, request):
        initial = super().get_changeform_initial_data(request)
        stations = own_stations(owner_for(request))
        if 'stations' not in initial and stations.count() == 1:
            initial['stations'] = [stations.first().pk]
        return {'starts_at': timezone.now(), **initial}

    def prepare(self, request, obj, form):
        content_changes.prepare_announcement(obj, owner_for(request), form.cleaned_data.get('stations') or ())

    def state(self, obj) -> str:
        status = self.change_status(obj)
        if status == ContentChangeStatus.PENDING:
            return PENDING
        if obj.status != AnnouncementStatus.ACTIVE:
            return REJECTED if status == ContentChangeStatus.REJECTED else DRAFT
        now = timezone.now()
        if obj.ends_at is not None and obj.ends_at <= now:
            return ENDED
        return SCHEDULED if obj.starts_at > now else SHOWN

    @display(description=_('Stations'))
    def stations_cell(self, obj):
        return ', '.join(station.title for station in obj.stations.all())

    def get_ui_detail_facts(self, request, obj):
        return [DetailRow(_('Stations'), self.stations_cell(obj))]

    def get_object_actions(self, request, obj):
        actions = list(super().get_object_actions(request, obj))
        if content_changes.can_stop(obj):
            actions.append(ObjectAction(_('Stop'), reverse('admin:partners_partnerannouncement_stop', args=(obj.pk,)),
                                        kind='danger', container='dialog', size='sm', group=_('Stop')))
        return actions

    def get_urls(self):
        return [path('<path:object_id>/stop/', self.admin_site.admin_view(self.stop_view),
                     name='partners_partnerannouncement_stop')] + super().get_urls()

    def stop_view(self, request, object_id):
        """"Stop": listeners stop seeing it at once (no approval: it only takes away)."""
        announcement = self.one_of_its(request, object_id)
        if not content_changes.can_stop(announcement):
            raise PermissionDenied
        form = forms.Form(request.POST if request.method == 'POST' else None)
        if request.method == 'POST' and form.is_valid():
            content_changes.stop(announcement)
            return record_views.saved_response(self, request, announcement, toast=gettext('Announcement stopped'))
        return record_views.dialog_response(request, {
            **self.admin_site.each_context(request),
            'title': gettext('Stop “%(title)s”?') % {'title': announcement.title},
            'notice': gettext("Listeners stop seeing this announcement at once. To show it again, change its dates "
                              "and send it for approval."),
            'form': form, 'url': reverse('admin:partners_partnerannouncement_stop', args=(announcement.pk,)),
            'cancel': reverse('admin:partners_partnerannouncement_change', args=(announcement.pk,)),
            'submit': gettext('Stop announcement'), 'danger': True, 'opts': self.opts, 'original': announcement,
        })


def station_tables(request, station):
    """The station page's "Articles" and "Announcements" (admin/partner_stations.py): its latest five of each, a
    "+" to add one for it, and "N results" to the list filtered to it."""
    from superapp.apps.admin_portal.ui.record import TableModule, TableRow

    owner = owner_for(request)
    posts = with_change_status(PartnerPost.objects.filter(station=station), 'post').order_by('-published', '-pk')
    announcements = with_change_status(
        PartnerAnnouncement.objects.filter(owner=owner, stations=station), 'announcement').order_by('-starts_at', '-pk')
    post_admin = superapp_admin_site._registry[PartnerPost]
    announcement_admin = superapp_admin_site._registry[PartnerAnnouncement]
    tables = []
    for key, title, admin_, rows, cells, add_label, add_query, empty in (
        ('articles', _('Articles'), post_admin, posts,
         lambda row: [row.title, time_html(row.published)], _('Add an article'), f'?station={station.pk}',
         _("Articles appear here when we read the station's RSS feed, or when you add one.")),
        ('announcements', _('Announcements'), announcement_admin, announcements,
         lambda row: [row.title, time_html(row.starts_at)], _('Add an announcement'), f'?stations={station.pk}',
         _('Announcements you add for this station appear here.')),
    ):
        found = list(rows[:5])
        count = len(found) if len(found) < 5 else rows.count()
        model = admin_.model._meta.model_name
        tables.append(TableModule(
            key=f'partner-{key}', title=title, columns=[_('Title'), _('Date'), _('Status')],
            rows=[TableRow([*cells(row), pill(STATE_LABELS[admin_.state(row)], STATE_WORDS[admin_.state(row)])],
                           name=row.title,
                           href=reverse(f'admin:partners_{model}_change', args=(row.pk,))) for row in found],
            count=count, empty=empty, add_label=add_label, add_container='dialog',
            add=reverse(f'admin:partners_{model}_add') + add_query,
            more=f"{reverse(f'admin:partners_{model}_changelist')}?station={station.pk}" if count > 5 else '',
        ))
    return tables
