"""Announcements: the cards the website and the apps show above the station list, optionally sent as a push
notification.

The list (the apps' order) shows each one's state as a badge (Draft, Preview, Scheduled, Live, Ended), its reach and
its notification, with a view per state; "Change order" (the list's "…" menu and its notice) opens the page that
drags them into the order the apps show. An announcement's page shows its results (counted after the page loads),
its history, its settings as modules and its notification; "Send push notification" and "Send test notification"
confirm in a dialog and act on POST. A notification with variants is an A/B test (admin/announcement_push_test.py): the
same button starts it, and its module compares them. Editing opens Unfold's form (its tabs, the fields that show for the chosen
button or placement, the markdown preview)."""

import unfold.decorators
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import HttpResponse, HttpResponseNotAllowed, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.loader import render_to_string
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import escape, format_html, format_html_join
from django.utils.translation import gettext_lazy as _
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin, SuperAppTabularInline
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui import containers, crumbs, record
from superapp.apps.admin_portal.ui.pages import Action, DetailCard, DetailRow, MenuItem, QuickFilter, Stat
from superapp.apps.admin_portal.ui.record import DetailSection, time_html
from superapp.apps.admin_portal.ui.record_actions import ObjectAction
from superapp.apps.admin_portal.ui.table import short_date
from superapp.apps.admin_portal.utils.post_actions import shows_own_page

from ..forms.announcement_admin import AnnouncementAdminForm, HidePreset
from ..models import Announcement, AnnouncementImage, AnnouncementSettings, AnnouncementStatus, PushSchedule, PushWinner
from ..models.announcement_events import AnnouncementEventTarget, AnnouncementEventType
from ..services import announcement_order, announcement_push, announcement_push_test, announcement_stats
from . import announcement_history, announcement_push_test as push_test_admin, confirm
from .picture_cells import picture_name

HTTP_ACTIONS = "action_type == 'external' || action_type == 'in_app_browser'"
ANNOUNCEMENTS = (_('Announcements'), ('radio_crestin.announcement', 'radio_crestin.announcementcategory'))
STATE_LABELS = {'live': 'success', 'scheduled': 'info', 'preview': 'primary', 'draft': '', 'ended': ''}
STATE_TEXT = {
    'live': _('Live'), 'scheduled': _('Scheduled'), 'preview': _('Preview'), 'draft': _('Draft'), 'ended': _('Ended'),
}
# The card's icon (models ICON_NAMES) as the theme's icon in the list, where the theme has one.
ICONS = {'calendar': 'calendar', 'heart': 'heart', 'star': 'star', 'bell': 'bell', 'info': 'info',
         'warning': 'warning', 'play': 'play', 'bible': 'book'}
START_TEST = _('Start the A/B test')
ALREADY_TESTED = _('It was sent as an A/B test: each phone gets it once. To send another, make a new announcement.')
NOTHING_TO_PICK = _('The rest already got a winner, or there is no rest to send it to.')
NOT_CONFIGURED = _('Push is not configured: set FIREBASE_SERVICE_ACCOUNT_JSON to send notifications.')
TARGET_LABELS = {
    AnnouncementEventTarget.CARD: _('card'), AnnouncementEventTarget.BUTTON: _('button'),
    AnnouncementEventTarget.LINK: _('description link'), '': _('unknown'),
}


def _http(a):
    return a.action_type in ('external', 'in_app_browser')


def _button(a):
    return a.action_type != 'none'


def _push(a):
    return a.push_enabled


def _ab_test(a):
    return a.push_enabled and a.push_ab_test


def _ab_winner(a):
    return _ab_test(a) and a.push_ab_percent < 100


# The record page shows a field only where the form would (conditional_fields, the same rules on the saved values;
# the hide rules follow the values the "Hide it after clicks" preset set).
SHOWN_WHEN = {
    'stations': lambda a: a.placement == 'station',
    'owner': lambda a: a.owner_id is not None,  # a station owner's (partners admin/partner_content.py)
    'action_label': _button,
    'action_url': lambda a: _http(a) or a.action_type == 'share',
    'share_text': lambda a: a.action_type == 'share',
    'count_stations': lambda a: a.count_on == 'playbacks',
    'web_link_target': _http,
    'android_intent_uri': lambda a: a.action_type == 'android_intent',
    'fallback_url': lambda a: a.action_type == 'android_intent',
    'station': lambda a: a.action_type == 'station',
    'form': lambda a: a.action_type == 'form',
    'button_style': _button,
    'button_color': _button,
    'button_text_color': _button,
    'button_icon': _button,
    'push_schedule': _push,
    'push_title': _push,
    'push_body': _push,
    'push_image': _push,
    'push_subtitle': _push,
    'push_color': _push,
    'push_ab_test': _push,
    'push_ab_percent': _ab_test,
    'push_ab_winner': _ab_winner,
    'push_ab_hours': lambda a: _ab_winner(a) and a.push_ab_winner == PushWinner.AUTO,
    'hide_after_clicks': lambda a: a.hide_after_clicks is not None,
    'impressions_after_click': lambda a: a.impressions_after_click is not None,
    'hide_click_target': lambda a: a.hide_after_clicks is not None,
}


def shown_fields(fields, announcement):
    """A fieldset's fields the record page shows for this announcement (a line of several keeps those that show)."""
    kept = []
    for field in fields:
        if isinstance(field, (list, tuple)):
            line = tuple(name for name in field if name in shown_fields([name], announcement))
            if line:
                kept.append(line if len(line) > 1 else line[0])
        elif field != 'preview_links_display' and SHOWN_WHEN.get(field, lambda a: True)(announcement):
            kept.append(field)
    return kept


def state_of(announcement, now=None):
    """What the announcement is doing now: draft, preview, scheduled (active, not started), live or ended."""
    if announcement.status == AnnouncementStatus.DRAFT:
        return 'draft'
    if announcement.status == AnnouncementStatus.PREVIEW:
        return 'preview'
    now = now or timezone.now()
    if announcement.starts_at > now:
        return 'scheduled'
    if announcement.ends_at is not None and announcement.ends_at <= now:
        return 'ended'
    return 'live'


def live_q():
    now = timezone.now()
    return Q(status=AnnouncementStatus.ACTIVE, starts_at__lte=now) & (Q(ends_at__isnull=True) | Q(ends_at__gt=now))


def scheduled_q():
    return Q(status=AnnouncementStatus.ACTIVE, starts_at__gt=timezone.now())


def ended_q():
    return Q(status=AnnouncementStatus.ACTIVE, ends_at__lte=timezone.now())


def _once(obj, key, compute):
    """Computed once per object per request: a page reads some values in several places."""
    computed = obj.__dict__.setdefault('_admin_once', {})
    if key not in computed:
        computed[key] = compute()
    return computed[key]


def _percent(rate):
    return '—' if rate is None else f'{rate * 100:.1f}%'


def _number(value):
    return f'{value or 0:,}'


def push_state(obj):
    """The notification in words: sent (when, to how many), waiting for the start time, being sent, or not sent."""
    test = push_test_admin.sent_test(obj)
    if test is not None and (test.sent_at is None or announcement_push_test.can_pick(test)):
        return _('A/B test sent to %(count)s phones') % {'count': _number(obj.push_sent_count)}
    if obj.push_sent_at:
        return format_html(_('Sent {when} to {count} phones'), when=short_date(obj.push_sent_at),
                           count=_number(obj.push_sent_count))
    if obj.push_confirmed_at and obj.push_schedule == PushSchedule.AT_START and obj.starts_at > timezone.now():
        return _('Sends at the start time')
    if obj.push_confirmed_at:
        return _('Sending…')
    if obj.push_enabled:
        return _('Not sent yet')
    return ''


class AnnouncementImageInline(SuperAppTabularInline):
    model = AnnouncementImage
    extra = 0
    fields = ['image', 'caption', 'markdown_to_paste']
    readonly_fields = ['markdown_to_paste']
    verbose_name_plural = _('Page images')

    @admin.display(description=_('Markdown to paste'))
    def markdown_to_paste(self, obj):
        return format_html('<code class="el-mono">{}</code>', obj.markdown) if obj and obj.pk else '—'


@admin.register(Announcement, site=superapp_admin_site)
class AnnouncementAdmin(SuperAppModelAdmin):
    form = AnnouncementAdminForm
    inlines = [push_test_admin.PushVariantInline, AnnouncementImageInline]
    list_display = [
        'title_cell', 'state_badge', 'placement', 'runs_cell', 'impressions', 'unique_viewers_display',
        'click_rate_display', 'push_cell', 'category', 'slug', 'starts_at', 'ends_at', 'unique_clickers_display',
        'dismissals', 'push_sent_count',
    ]
    # Until a person chooses them (Table settings): the table fits 1280 px, its primary column 10rem or wider.
    default_hidden_columns = (
        'category', 'slug', 'starts_at', 'ends_at', 'unique_clickers_display', 'dismissals', 'push_sent_count',
        'placement', 'unique_viewers_display', 'push_cell',
    )
    list_select_related = ['category', 'push_test']
    # The apps' order (drag them on the "Change order" page).
    ordering = ['position', 'id']
    # Unfold's full add page: the admin theme's add dialog has no tabs or conditional fields.
    ui_add_dialog = False
    # The record page is the theme's; editing stays on Unfold's form (_ui_form_request below).
    ui_detail = True
    ui_section = ANNOUNCEMENTS
    ui_status_column = 'state_badge'
    ui_quick_filters = (
        QuickFilter('live', _('Live'), q=live_q),
        QuickFilter('scheduled', _('Scheduled'), q=scheduled_q),
        QuickFilter('preview', _('Preview'), q=Q(status=AnnouncementStatus.PREVIEW)),
        QuickFilter('draft', _('Draft'), q=Q(status=AnnouncementStatus.DRAFT)),
        QuickFilter('ended', _('Ended'), q=ended_q),
        QuickFilter('notifications', _('With a notification'), q=Q(push_enabled=True), more=True),
        QuickFilter('ab_tests', _('With an A/B test'), q=Q(push_enabled=True, push_ab_test=True), more=True),
        QuickFilter('owners', _('From station owners'), q=Q(owner__isnull=False), more=True),
    )
    ui_empty_text = _('Announcements show as a card above the stations on the website and in the apps.')
    ui_create_description = _('A card above the stations, optionally a push notification')
    MAX_REORDER_ROWS = 1000
    list_filter = ['status', 'placement', 'category', 'push_enabled', 'starts_at']
    search_fields = ['title', 'slug']
    autocomplete_fields = [
        'category', 'station', 'stations', 'test_devices', 'form', 'count_stations', 'owner',
    ]
    readonly_fields = [
        'push_status_display', 'preview_links_display',
        'push_confirmed_at', 'push_sent_at', 'push_sent_count',
        'impressions', 'clicks', 'secondary_clicks', 'dismissals', 'page_views', 'push_opens', 'video_plays',
        'created_at', 'updated_at',
    ]
    actions_detail = ['send_push_notification', 'send_test_notification']
    MAX_TEST_DEVICES = 50
    conditional_fields = {
        'stations': "placement == 'station'",
        'action_label': "action_type != 'none'",
        'action_url': f"{HTTP_ACTIONS} || action_type == 'share'",
        'share_text': "action_type == 'share'",
        'count_stations': "count_on == 'playbacks'",
        'web_link_target': HTTP_ACTIONS,
        'android_intent_uri': "action_type == 'android_intent'",
        'fallback_url': "action_type == 'android_intent'",
        'station': "action_type == 'station'",
        'form': "action_type == 'form'",
        'button_style': "action_type != 'none'",
        'button_color': "action_type != 'none'",
        'button_text_color': "action_type != 'none'",
        'button_icon': "action_type != 'none'",
        'push_schedule': 'push_enabled == true',
        'push_title': 'push_enabled == true',
        'push_body': 'push_enabled == true',
        'push_image': 'push_enabled == true',
        'push_subtitle': 'push_enabled == true',
        'push_color': 'push_enabled == true',
        'push_ab_test': 'push_enabled == true',
        'push_ab_percent': 'push_enabled == true && push_ab_test == true',
        'push_ab_winner': 'push_enabled == true && push_ab_test == true && push_ab_percent < 100',
        'push_ab_hours': "push_enabled == true && push_ab_test == true && push_ab_percent < 100 && "
                         f"push_ab_winner == '{PushWinner.AUTO}'",
        'hide_after_clicks': f"hide_preset == '{HidePreset.CLICKS}' || hide_preset == '{HidePreset.CLICKS_THEN_IMPRESSIONS}'",
        'impressions_after_click': f"hide_preset == '{HidePreset.CLICKS_THEN_IMPRESSIONS}'",
        'hide_click_target': f"hide_preset && hide_preset != '{HidePreset.NEVER}'",
    }
    fieldsets = [
        (_('Content'), {'classes': ['tab'], 'fields': [
            'slug', 'category', 'status', 'preview_links_display', 'icon_name', 'icon_image', 'icon_size', 'title',
            'body_markdown',
        ]}),
        (_('Where it shows'), {'classes': ['tab'], 'fields': ['placement', 'stations', 'owner']}),
        (_('Button & page'), {'classes': ['tab'], 'fields': [
            'action_type', 'action_label', 'action_url', 'web_link_target',
            'android_intent_uri', 'fallback_url', 'station', 'form', 'share_text',
            ('button_style', 'button_icon'), ('button_color', 'button_text_color'),
            'page_title', 'page_cover_image', 'page_markdown',
        ]}),
        (_('Schedule & display'), {'classes': ['tab'], 'fields': [
            ('starts_at', 'ends_at'), 'hide_after_seconds',
        ]}),
        (_('Show & hide'), {'classes': ['tab'], 'description': _(
            "When it shows and stops showing on a device. Each device counts on its own; every hide rule "
            "that is set can hide it, whichever comes first. \"Show it after\" and \"Hidden for\" count "
            "what \"Waits count\" says. Changing the slug starts every count again."), 'fields': [
            'dismissible', 'max_impressions',
            'hide_preset', 'hide_after_clicks', 'impressions_after_click', 'hide_click_target',
            'count_on', 'count_stations', 'show_after', ('show_again_times', 'show_again_after'),
        ]}),
        (_('Who sees it'), {'classes': ['tab'], 'description': _(
            "Everything active is in the public list; filters only decide where it is shown, they don't "
            "keep it secret. Use the Preview status for unpublished content."), 'fields': [
            'platforms', 'countries_include', 'countries_exclude', 'locales',
            ('min_app_version', 'max_app_version'),
        ]}),
        (_('Notification'), {'classes': ['tab'], 'fields': [
            'push_enabled', 'push_schedule', 'push_title', 'push_body', 'push_image', 'push_subtitle', 'push_color',
            'push_ab_test', 'push_ab_percent', 'push_ab_winner', 'push_ab_hours',
            'push_status_display', 'test_devices',
        ]}),
        # The rail's Details shows them.
        (_('Timestamps'), {'classes': ['ui-form-only'], 'fields': ['created_at', 'updated_at']}),
    ]

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if obj is None:
            return [(name, options) for name, options in fieldsets if 'ui-form-only' not in options['classes']]
        if not record.wants_record_page(request):
            return fieldsets
        # The record page: only the fields that apply to this announcement; the preview links are a rail section
        # (Preview status only).
        return [(name, {**options, 'fields': shown_fields(options['fields'], obj)}) for name, options in fieldsets]

    def get_inlines(self, request, obj):
        inlines = super().get_inlines(request, obj)
        if obj is not None and record.wants_record_page(request):  # its A/B test module shows the variants
            return [inline for inline in inlines if inline is not push_test_admin.PushVariantInline]
        return inlines

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        announcement_push_test.name_variants(form.instance)

    def _ui_form_request(self, request, add):
        # Editing an announcement is Unfold's form, never the theme's: only it shows the fields that depend on the
        # chosen button or placement (conditional_fields) and keeps the tabs.
        return False

    # ------------------------------------------------------------ list

    def changelist_view(self, request, extra_context=None):
        if request.method == 'POST' and '_save' in request.POST and self.has_change_permission(request):
            response = self._save_order(request)
            if response is not None:
                return response
        return super().changelist_view(request, extra_context)

    def _save_order(self, request, back=None):
        """A reorder's Save: the posted rows, in their new order, take the positions they held.

        The posted rows may be only some of them (a filtered or paged list, as Unfold's sortable list posted), so
        they get back their own positions and the others keep theirs. Returns None when the form isn't a reorder.
        """
        try:
            total = int(request.POST['form-TOTAL_FORMS'])
            rows = sorted(
                (int(request.POST[f'form-{index}-position']), index, int(request.POST[f'form-{index}-id']))
                for index in range(min(total, self.MAX_REORDER_ROWS))
            )
        except (KeyError, ValueError):
            return None  # let Django's list form report what's wrong
        moved = announcement_order.reorder([announcement_id for _, _, announcement_id in rows])
        self.message_user(request, _('Order saved: %(count)s announcements moved.') % {'count': moved},
                          messages.SUCCESS)
        return redirect(back or request.get_full_path())

    def get_queryset(self, request):
        queryset = super().get_queryset(request).select_related('category', 'push_test')
        # Only the list shows the unique counts; the record page has its own Results module.
        if request.resolver_match and request.resolver_match.url_name.endswith('_changelist'):
            queryset = announcement_stats.with_unique_counts(queryset)
        return queryset

    def get_ui_callout(self, request):
        if not self.has_change_permission(request):
            return None
        action = Action(_('Change order'), href=reverse('admin:radio_crestin_announcement_reorder'), variant='link')
        return {'icon': 'bulb', 'text': _('The website and the apps show the live announcements in this order.'),
                'action': action, 'dismiss': 'announcement-order'}

    def get_ui_menu(self, request):
        if not self.has_change_permission(request):
            return []
        return [MenuItem(_('Change order'), href=reverse('admin:radio_crestin_announcement_reorder'), icon='updown')]

    @display(description=_('Title'), ordering='title')
    def title_cell(self, obj):
        icon_url = obj.icon_image.url if obj.icon_image else None
        return picture_name(icon_url, obj.title, placeholder=ICONS.get(obj.icon_name, 'bell'))

    @display(description=_('Status'), ordering='status', label=STATE_LABELS)
    def state_badge(self, obj):
        state = state_of(obj)
        return state, STATE_TEXT[state]

    @display(description=_('Runs'), ordering='starts_at')
    def runs_cell(self, obj):
        if obj.ends_at:
            return format_html('{} – {}', short_date(obj.starts_at), short_date(obj.ends_at))
        return format_html(_('From {start}'), start=short_date(obj.starts_at))

    @display(description=_('Notification'), ordering='push_sent_at')
    def push_cell(self, obj):
        return push_state(obj) or None

    @display(description=_('Unique viewers'), ordering='unique_viewers')
    def unique_viewers_display(self, obj):
        return obj.unique_viewers or 0

    @display(description=_('Unique clickers'), ordering='unique_clickers')
    def unique_clickers_display(self, obj):
        return obj.unique_clickers or 0

    @display(description=_('Click rate'))
    def click_rate_display(self, obj):
        return _percent(announcement_stats.click_rate(obj.unique_clickers, obj.unique_viewers))

    # ------------------------------------------------------------ change order

    def reorder_view(self, request):
        """Every announcement in the apps' order: drag a row (or use its arrows), then Save order. Without scripts
        each arrow is a button that moves its row at once."""
        if not self.has_change_permission(request):
            raise PermissionDenied
        changelist = reverse('admin:radio_crestin_announcement_changelist')
        if request.method == 'POST':
            if '_save' in request.POST:
                return self._save_order(request, back=changelist) or redirect(request.path)
            self._move_one(request.POST.get('move', ''))
            return redirect(request.path)
        rows = list(Announcement.objects.order_by('position', 'id')[:self.MAX_REORDER_ROWS])
        for row in rows:
            row.state = state_of(row)
            row.state_text = STATE_TEXT[row.state]
            row.state_tone = {'live': 'positive', 'scheduled': 'info', 'preview': 'brand'}.get(row.state, 'neutral')
        return TemplateResponse(request, 'admin/radio_crestin/announcement/reorder.html', {
            **self.admin_site.each_context(request),
            'opts': self.model._meta,
            'title': _('Change order'),
            'crumbs': crumbs.trail(self, request),
            'rows': rows,
            'changelist_url': changelist,
        })

    def _move_one(self, move):
        """`<id>:up` or `<id>:down`: that announcement swaps places with its neighbour."""
        found, _sep, direction = move.partition(':')
        ids = list(Announcement.objects.order_by('position', 'id').values_list('id', flat=True))
        try:
            at = ids.index(int(found))
        except ValueError:
            return
        to = at - 1 if direction == 'up' else at + 1
        if 0 <= to < len(ids):
            ids[at], ids[to] = ids[to], ids[at]
            announcement_order.reorder(ids)

    # ------------------------------------------------------------ record page

    def get_ui_detail_title(self, request, obj):
        return obj.title

    def get_ui_detail_facts(self, request, obj):
        facts = [DetailRow(_('Slug'), obj.slug, mono=True, copy=True)]
        if obj.category_id:
            facts.append(DetailRow(_('Category'), obj.category.name))
        facts.append(DetailRow(_('Placement'), obj.get_placement_display()))
        return facts

    def get_ui_key_facts(self, request, obj):
        return [
            DetailRow(_('Starts'), time_html(obj.starts_at)),
            DetailRow(_('Ends'), time_html(obj.ends_at) if obj.ends_at else _('No end')),
            DetailRow(_('Impressions'), _number(obj.impressions)),
            DetailRow(_('Clicks'), _number(obj.clicks)),
            DetailRow(_('Notification'), push_state(obj) or _('Off')),
        ]

    def get_ui_detail_sections(self, request, obj):
        if obj.status != AnnouncementStatus.PREVIEW:
            return []
        settings = _once(obj, 'settings', AnnouncementSettings.load)
        return [DetailSection(str(_('Preview links')), [
            DetailRow(_('Website'), settings.website_preview_url, href=settings.website_preview_url),
            DetailRow(_('App'), settings.app_preview_url, copy=True),
        ])]

    def get_ui_cards(self, request, obj):
        results = render_to_string('admin/radio_crestin/announcement/results_loading.html', {
            'url': reverse('admin:radio_crestin_announcement_results', args=(obj.pk,))}, request=request)
        history = announcement_history.render(
            obj, announcement_stats.history(obj), _once(obj, 'settings', AnnouncementSettings.load).stats_updated_until,
            request.GET.get('history', 'days'), request=request)
        ab_test = push_test_admin.module(obj, self.has_change_permission(request, obj), request)
        return [DetailCard(html, before=_('Content')) for html in (ab_test, results, history) if html]

    def get_object_actions(self, request, obj):
        """Send the notification (primary while it is on and not sent), send a test, then Edit, history, Delete.
        Each is disabled with the reason when push isn't configured."""
        send_url = reverse('admin:radio_crestin_announcement_send_push_notification', args=(obj.pk,))
        test_url = reverse('admin:radio_crestin_announcement_send_test_notification', args=(obj.pk,))
        rest = [a for a in super().get_object_actions(request, obj) if a.url not in (send_url, test_url)]
        if not self.has_change_permission(request, obj):
            return rest
        configured = announcement_push.is_configured()
        reason = None if configured else NOT_CONFIGURED
        fresh = obj.push_enabled and not obj.push_sent_at and not obj.push_confirmed_at
        label = _('Send push notification again') if obj.push_sent_at else _('Send push notification')
        if push_test_admin.sent_test(obj) is not None:
            label, reason_to_send = _('Send push notification'), reason or ALREADY_TESTED
        else:
            reason_to_send = reason
            if announcement_push_test.is_on(obj):
                label = START_TEST
                # Later than that no worker took it: it can be started again.
                if push_test_admin.is_starting(obj) and (
                        obj.push_confirmed_at > timezone.now() - announcement_push_test.STUCK_AFTER):
                    reason_to_send = reason or _('The test is starting…')
        test_reason = reason or (None if obj.test_devices.exists() else _('Pick the test devices in Notification first.'))
        return [
            ObjectAction(label, send_url, kind='primary' if fresh else 'secondary', container='dialog', icon='send',
                         disabled_reason=reason_to_send),
            ObjectAction(_('Send test notification'), test_url, container='dialog', icon='send',
                         group=_('Notification'), disabled_reason=test_reason),
            *rest,
        ]

    def get_actions_detail(self, request, object_id):
        """The edit form's buttons: an A/B test's is called as on its page."""
        actions = super().get_actions_detail(request, object_id)
        announcement = Announcement.objects.select_related('push_test').filter(pk=object_id).first()
        if announcement and push_test_admin.sent_test(announcement) is None and announcement_push_test.is_on(announcement):
            for action in actions:
                if action.action_name.endswith('_send_push_notification'):
                    action.description = START_TEST
        return actions

    def results_view(self, request, object_id):
        """The Results module, loaded after the record page (counting unique devices reads the raw events)."""
        announcement = get_object_or_404(Announcement, pk=object_id)
        if not self.has_view_permission(request, announcement):
            raise PermissionDenied
        stats = announcement_stats.summary(announcement)
        targets = stats['clicks_by_target']
        response = TemplateResponse(request, 'admin/radio_crestin/announcement/results.html', {
            'stats': [
                Stat(_('Impressions'), _number(announcement.impressions)),
                Stat(_('Unique devices'), _number(stats['unique_viewers'])),
                Stat(_('Unique clickers'), _number(stats['unique_clickers'])),
                Stat(_('Click rate (unique)'), _percent(stats['click_rate'])),
                Stat(_('Closed (unique)'), _number(stats['unique_closers'])),
                Stat(_('Notification sent to'), _number(announcement.push_sent_count)),
            ],
            'events': [
                {**row, 'type': AnnouncementEventType(row['type']).label if row['type'] in AnnouncementEventType.values
                 else row['type'], 'events': _number(row['events'])}
                for row in stats['by_type_and_platform']
            ],
            'targets': [(label, _number(targets.get(key))) for key, label in TARGET_LABELS.items()],
        })
        response['Cache-Control'] = 'private, no-store'
        return response

    def stats_history_view(self, request, object_id):
        """The History module for one period (`?period=days|hours`): its tabs swap it in."""
        announcement = get_object_or_404(Announcement, pk=object_id)
        if not self.has_view_permission(request, announcement):
            raise PermissionDenied
        history = announcement_stats.history(announcement)
        html = announcement_history.render(announcement, history, AnnouncementSettings.load().stats_updated_until,
                                           request.GET.get('period', 'days'), request=request)
        return HttpResponse(html)

    @admin.display(description=_('Status'))
    def push_status_display(self, obj):
        if not announcement_push.is_configured():
            return render_to_string('ui/components/callout.html', {'tone': 'caution', 'text': NOT_CONFIGURED})
        if not obj or not obj.pk:
            return _('Save the announcement to see its reach.')
        # The reach counts every device the filters match, so it loads after the page (push_reach_view).
        reach_url = reverse('admin:radio_crestin_announcement_push_reach', args=(obj.pk,))
        lines = [format_html('<span hx-get="{}" hx-trigger="load" hx-swap="innerHTML">{}</span>',
                             reach_url, _('Reach: counting…'))]
        if obj.push_sent_at:
            lines.append(_('Sent %(when)s to %(count)s phones.') % {
                'when': timezone.localtime(obj.push_sent_at).strftime('%d %b %Y %H:%M'),
                'count': _number(obj.push_sent_count),
            })
        elif obj.push_confirmed_at and obj.push_schedule == PushSchedule.AT_START:
            lines.append(_('Confirmed; it will be sent at the start time.'))
        if push_test_admin.sent_test(obj) is None:
            lines.append(_('Use "Start the A/B test" at the top of the page to send it.')
                         if announcement_push_test.is_on(obj) else
                         _('Use "Send push notification" at the top of the page to send it.'))
        return format_html_join('', '<div>{}</div>', ((line,) for line in lines))

    @admin.display(description=_('Preview links'))
    def preview_links_display(self, obj):
        settings = _once(obj, 'settings', AnnouncementSettings.load) if obj else AnnouncementSettings.load()
        return format_html(
            '<div>{}</div><div><a class="el-link" href="{}" target="_blank" rel="noopener">{}</a></div>'
            '<div><code class="el-mono">{}</code></div>',
            _('With the Preview status, it shows only through these links (the token is in Announcement Settings):'),
            settings.website_preview_url, settings.website_preview_url, settings.app_preview_url,
        )

    # ------------------------------------------------------------ push actions

    @shows_own_page
    @unfold.decorators.action(description=_('Send a test notification to these devices'), permissions=['change'])
    def send_test_notification(self, request, object_id):
        announcement = get_object_or_404(Announcement.objects.select_related('category'), pk=object_id)
        if not announcement_push.is_configured():
            return confirm.refused(self, request, object_id, NOT_CONFIGURED)
        if request.method not in ('GET', 'POST'):
            return HttpResponseNotAllowed(['GET', 'POST'])
        devices = list(announcement.test_devices.all())
        if not devices:
            return confirm.refused(self, request, object_id,
                                   _('Pick the test devices in the Notification tab and save first.'), messages.WARNING)
        if len(devices) > self.MAX_TEST_DEVICES:
            return confirm.refused(self, request, object_id,
                                   _('At most %(max)s test devices.') % {'max': self.MAX_TEST_DEVICES})
        # An A/B test: every device gets each variant, to see them all.
        contents = list(announcement_push_test.contents(announcement).values()) if (
            announcement_push_test.is_on(announcement)) else None
        if request.method == 'GET' or request.POST.get('confirm') != 'yes':
            return confirm.confirm(self, request, announcement, title=_('Send a test notification to these devices'),
                                   submit=_('Send test notification'), size='md',
                                   template='admin/radio_crestin/announcement/test_confirmation.html',
                                   lines=[announcement_push.notification_title(announcement),
                                          announcement_push.notification_body(announcement)],
                                   previews=push_test_admin.previews(announcement) if contents else None,
                                   items=[str(device) for device in devices])
        result = announcement_push.send_test(announcement, contents)
        without_token = len(devices) - result['sent'] - result['failed']
        return confirm.done(self, request, announcement, _(
            'Test notification sent to %(sent)s device(s); %(failed)s failed; %(without)s without a push token.'
        ) % {'sent': result['sent'], 'failed': result['failed'], 'without': max(without_token, 0)})

    def get_urls(self):
        view = self.admin_site.admin_view
        return [
            path('reorder/', view(self.reorder_view), name='radio_crestin_announcement_reorder'),
            path('<path:object_id>/push-reach/', view(self.push_reach_view),
                 name='radio_crestin_announcement_push_reach'),
            path('<path:object_id>/push-test/', view(self.push_test_view), name='radio_crestin_announcement_push_test'),
            path('<path:object_id>/pick-winner/<str:letter>/', view(self.pick_winner_view),
                 name='radio_crestin_announcement_pick_winner'),
            path('<path:object_id>/results/', view(self.results_view), name='radio_crestin_announcement_results'),
            path('<path:object_id>/stats-history/', view(self.stats_history_view),
                 name='radio_crestin_announcement_stats_history'),
            path('<path:object_id>/history.csv', view(self.history_csv_view),
                 name='radio_crestin_announcement_history_csv'),
        ] + super().get_urls()

    def history_csv_view(self, request, object_id):
        """The History module's CSV download: ?granularity=day (default) or hour."""
        announcement = get_object_or_404(Announcement, pk=object_id)
        if not self.has_view_permission(request, announcement):
            raise PermissionDenied
        return announcement_history.csv_response(announcement, request.GET.get('granularity', 'day'))

    def push_reach_view(self, request, object_id):
        """The phones a send would reach (the Notification module loads it after the page): its sentence for
        htmx, the numbers as JSON otherwise."""
        announcement = get_object_or_404(Announcement, pk=object_id)
        if not self.has_view_permission(request, announcement):
            raise PermissionDenied
        reach = announcement_push.reach(announcement)
        text = _('Reach: Android %(android)s · iPhone %(ios)s · without token %(without)s') % {
            'android': _number(reach['android']), 'ios': _number(reach['ios']),
            'without': _number(reach['without_token']),
        }
        if request.headers.get('HX-Request'):
            response = HttpResponse(escape(text))
        else:
            response = JsonResponse({**reach, 'text': str(text)})
        response['Cache-Control'] = 'private, no-store'
        return response

    # ------------------------------------------------------------ A/B test

    def push_test_view(self, request, object_id):
        """The A/B test module by itself: it asks for its numbers again while a send runs and while opens come. Once
        the test moved on from the stage the page shows (?stage=), the whole page is drawn again instead."""
        announcement = get_object_or_404(Announcement.objects.select_related('push_test'), pk=object_id)
        if not self.has_view_permission(request, announcement):
            raise PermissionDenied
        if request.GET.get('stage', push_test_admin.stage(announcement)) != push_test_admin.stage(announcement):
            return containers.saved()
        response = HttpResponse(push_test_admin.module(
            announcement, self.has_change_permission(request, announcement), request))
        response['Cache-Control'] = 'private, no-store'
        return response

    def pick_winner_view(self, request, object_id, letter):
        """"Send B to the rest": asks first, then makes it the winner and sends it to the phones left out."""
        announcement = get_object_or_404(Announcement.objects.select_related('push_test'), pk=object_id)
        if not self.has_change_permission(request, announcement):
            raise PermissionDenied
        if request.method not in ('GET', 'POST'):
            return HttpResponseNotAllowed(['GET', 'POST'])
        if not announcement_push.is_configured():
            return confirm.refused(self, request, object_id, NOT_CONFIGURED)
        variant = get_object_or_404(announcement.push_variants, letter=letter)
        test = push_test_admin.sent_test(announcement)
        if test is None or not announcement_push_test.can_pick(test):
            return confirm.refused(self, request, object_id, NOTHING_TO_PICK)
        if request.method == 'GET' or request.POST.get('confirm') != 'yes':
            return confirm.confirm(
                self, request, announcement, title=_('Send variant %(letter)s to the rest') % {'letter': letter},
                submit=_('Send now'), size='md', cautious=True,
                template='admin/radio_crestin/announcement/pick_winner_confirmation.html',
                item=push_test_admin.sent_preview(variant), variant=variant,
                best=announcement_push_test.best(list(announcement.push_variants.all())),
                not_live=not announcement.is_live())
        if not announcement_push_test.pick(test, variant, by_staff=True):
            return confirm.refused(self, request, object_id, NOTHING_TO_PICK)
        return confirm.done(self, request, announcement, _('The variant is being sent to the rest.'))

    @shows_own_page
    @unfold.decorators.action(description=_('Send push notification'), permissions=['change'])
    def send_push_notification(self, request, object_id):
        announcement = get_object_or_404(Announcement.objects.select_related('category'), pk=object_id)
        if not announcement_push.is_configured():
            return confirm.refused(self, request, object_id, NOT_CONFIGURED)
        if request.method not in ('GET', 'POST'):
            return HttpResponseNotAllowed(['GET', 'POST'])
        if push_test_admin.sent_test(announcement) is not None:
            return confirm.refused(self, request, object_id, ALREADY_TESTED)
        if request.method == 'POST' and request.POST.get('confirm') == 'yes':
            return self._confirm_push(request, announcement)
        return self._push_confirmation(request, announcement)

    def _waits_for_start(self, announcement):
        return announcement.push_schedule == PushSchedule.AT_START and announcement.starts_at > timezone.now()

    def _push_confirmation(self, request, announcement):
        reach = announcement_push.reach(announcement)
        waits = self._waits_for_start(announcement)
        if announcement_push_test.is_on(announcement):
            plan = push_test_admin.plan(announcement, reach)
            return confirm.confirm(
                self, request, announcement, title=START_TEST, size='md', cautious=True,
                submit=(_('Confirm for the start time') if waits else _('Start the test'))
                if waits or not plan['too_few'] else None,
                template='admin/radio_crestin/announcement/push_test_confirmation.html',
                announcement=announcement, plan=plan, waits_for_start=waits,
                not_live=not announcement.is_live() and not waits,
            )
        can_send = bool(reach['total'] or waits)
        return confirm.confirm(
            self, request, announcement, title=_('Send push notification'), size='md', cautious=True,
            submit=(_('Confirm for the start time') if waits else _('Send now')) if can_send else None,
            template='admin/radio_crestin/announcement/push_confirmation.html',
            announcement=announcement, reach=reach,
            push_title=announcement_push.notification_title(announcement),
            push_body=announcement_push.notification_body(announcement),
            waits_for_start=waits, not_live=not announcement.is_live() and not waits,
        )

    def _confirm_push(self, request, announcement):
        from ..tasks.send_announcement_push import send_announcement_push

        now = timezone.now()
        Announcement.objects.filter(pk=announcement.pk).update(push_enabled=True, push_confirmed_at=now)
        if self._waits_for_start(announcement):
            Announcement.objects.filter(pk=announcement.pk).update(push_sent_at=None)
            text = _('Confirmed. The notification will be sent at the start time.')
        else:
            send_announcement_push.delay(announcement.pk)
            text = _('The notification is being sent. The count appears here when it is done.')
        # The record page shows it as it re-renders ("Sending…", "Sends at the start time").
        return confirm.done(self, request, announcement, text, shown=True)
