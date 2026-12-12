"""The inbox in the admin, drawn by admin_portal's theme like every other list and record page.

- The list: the folders are its views (Inbox first, then Drafts, Sent, Archive, Spam; the title says the current
  one), with the theme's search, filters (the mailbox, when there are several), table and bulk bar (Archive or Move
  to Inbox, Report spam, Mark as read / unread). A row: who wrote (or, in Sent and Drafts, to whom) with how many
  emails, the subject and the start of the last email, a paperclip for files, the date; unread ones carry a dot and
  a bold subject. "Compose" is the page's primary button.
- A conversation's page (`ui_record_context`): its subject as the title, a card per email (the folded ones on one
  line) and a band at the end to reply, reply all or forward (templates/admin/email/inbox/conversation.html); the
  rail holds its details (mailbox, people, contact, folder). Archive, spam and unread are the header's actions.
  Opening it reads it; the browser's own prefetch of an unread one is refused, so only the real opening counts.
- Composing is a page of its own (views/inbox.py compose_view)."""
from collections import defaultdict
from dataclasses import replace
from functools import partial

from django.contrib import admin
from django.contrib.admin.utils import unquote
from django.db.models import Min
from django.db.models.functions import Coalesce
from django.http import HttpResponse, HttpResponseRedirect
from django.template.loader import render_to_string
from django.urls import path, reverse
from django.utils.html import format_html
from django.utils.http import urlencode
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext
from django.utils.translation import pgettext_lazy
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.templatetags.ui import icon, pill
from superapp.apps.admin_portal.ui.htmx import is_speculation
from superapp.apps.admin_portal.ui.list_views import VIEW_VAR
from superapp.apps.admin_portal.ui.pages import Action, Crumb, DetailRow, QuickFilter
from superapp.apps.admin_portal.ui.record import DetailSection
from superapp.apps.admin_portal.ui.record_actions import ObjectAction
from superapp.apps.email.models import Attachment, Direction, Email, Mailbox, Status, Thread
from superapp.apps.email.services import folders, threads
from superapp.apps.email.views import inbox

ARCHIVE = pgettext_lazy('email action', 'Archive')
MOVES = {
    'archive': ARCHIVE,
    'move_to_inbox': _('Move to Inbox'),
    'spam': _('Report spam'),
    'not_spam': _('Not spam'),
    'read': _('Mark as read'),
    'unread': _('Mark as unread'),
}
# What each move leaves the conversation as (read and unread count its emails instead: services/threads.py).
FLAGS = {
    'archive': {'is_archived': True},
    'move_to_inbox': {'is_archived': False, 'is_spam': False},
    'spam': {'is_spam': True},
    'not_spam': {'is_spam': False, 'is_archived': False},
}
# A move from a conversation's page goes back to the list (Gmail's way); these stay on the conversation.
STAYS = {'read', 'move_to_inbox', 'not_spam'}


def unread_badge(request):
    """Sidebar badge: conversations in the Inbox with unread mail. Unfold reads a badge twice a page (a lazy value,
    evaluated each time): it is counted once per request."""
    counted = getattr(request, '_unread_mail_badge', None)
    if counted is None:
        counted = str(folders.unread_count())
        if request is not None:
            request._unread_mail_badge = counted
    return counted


def move(thread: Thread, action: str) -> None:
    if action == 'read':
        threads.mark_read(thread)
    elif action == 'unread':
        threads.mark_unread(thread)
    else:
        for field, value in FLAGS[action].items():
            setattr(thread, field, value)
        thread.save(update_fields=['is_archived', 'is_spam', 'updated_at'])


def folder_of(request) -> str:
    """The folder a list request shows (its view), else the default one."""
    asked = request.GET.get(VIEW_VAR, '')
    return asked if asked in folders.FOLDERS else folders.DEFAULT


def summarize(rows, folder: str) -> None:
    """What a page's rows show, in two queries for the page: who wrote (names, "me" for us), or, in Sent and Drafts,
    whom we wrote to (by the names their emails gave); how many emails; a draft; files."""
    ids = [thread.pk for thread in rows]
    emails = (Email.objects.filter(thread_id__in=ids).exclude(metadata__has_key='answers_forward_of')
              .order_by('created_at').values('thread_id', 'direction', 'status', 'from_name', 'from_email', 'to_emails'))
    with_files = set(Attachment.objects.filter(email__thread_id__in=ids, is_inline=False)
                     .values_list('email__thread_id', flat=True))
    by_thread = defaultdict(list)
    for row in emails:
        by_thread[row['thread_id']].append(row)
    to_them = folder in ('sent', 'drafts')
    me = gettext('me')
    for thread in rows:
        found = by_thread[thread.pk]
        sent = [row for row in found if row['status'] != Status.DRAFT]
        known = {row['from_email'].lower(): row['from_name'] for row in found if row['from_name']}
        if to_them:
            people = [known.get(address.lower()) or address
                      for row in found if row['direction'] == Direction.OUTGOING for address in row['to_emails']]
        else:
            people = [me if row['direction'] == Direction.OUTGOING else row['from_name'] or row['from_email']
                      for row in sent]
        names = list(dict.fromkeys(people))
        thread.row_names = ', '.join(names[-3:]) or thread.mailbox.email
        thread.row_to = to_them
        thread.row_count = len(sent)
        thread.row_draft = len(sent) < len(found)
        thread.row_files = thread.pk in with_files


def inbox_changelist(base):
    class InboxChangeList(base):
        def get_results(self, request):
            super().get_results(request)
            summarize(self.result_list, self.ui_view.id if self.ui_view is not None else folders.DEFAULT)

        def ui_filtered(self):
            """An empty folder is a folder with nothing in it (the theme's empty state), not "No results": only a
            search or a filter narrows it."""
            return bool(self.has_active_filters or self.ui_extra_lookups or self.query)

    return InboxChangeList


@admin.register(Thread, site=superapp_admin_site)
class InboxAdmin(SuperAppModelAdmin):
    list_display = ('people', 'conversation', 'date')
    list_display_links = ('people',)
    list_select_related = ('mailbox',)
    search_fields = ('subject',)  # the search box; get_search_results searches the emails too
    readonly_fields = ('subject',)
    fields = ('subject',)
    actions = ('archive', 'move_to_inbox', 'report_spam', 'not_spam', 'mark_read', 'mark_unread')
    ui_quick_filters = tuple(QuickFilter(key, label, q=partial(folders.q, key)) for key, label in folders.FOLDERS.items())
    ui_default_view = folders.DEFAULT
    ui_all_tab = False
    ui_primary_column = 'conversation'
    ui_primary_lines = 1
    ui_row_edit = False
    ui_edit_action = False
    ui_activity = False
    ui_notes = False

    class Media:
        css = {'all': ('email/inbox.css',)}
        js = ('email/inbox.js',)

    def has_add_permission(self, request):
        return False  # "Compose" writes an email (views/inbox.py)

    def has_delete_permission(self, request, obj=None):
        return False  # a conversation is archived, never deleted from here

    def has_import_permission(self, request):
        return False

    def has_export_permission(self, request):
        return False  # people's mail stays here

    def get_urls(self):
        view = self.admin_site.admin_view
        return [
            path('compose/', view(lambda request: inbox.compose_view(request, self)), name='email_thread_compose'),
            path('compose/<uuid:draft_id>/', view(lambda request, draft_id: inbox.compose_view(request, self, draft_id)),
                 name='email_thread_compose_draft'),
            path('attachment/<uuid:pk>/', view(lambda request, pk: inbox.attachment(request, self, pk)),
                 name='email_attachment'),
            path('<uuid:pk>/status/', view(lambda request, pk: inbox.thread_status(request, self, pk)),
                 name='email_thread_status'),
            path('<uuid:pk>/move/<str:action>/', view(lambda request, pk, action: self.move_view(request, pk, action)),
                 name='email_thread_move'),
            path('<uuid:pk>/email/', view(lambda request, pk: inbox.email_action(request, self, pk)),
                 name='email_thread_email'),
            *super().get_urls(),
        ]

    # ------------------------------------------------------------ the list

    def get_changelist(self, request, **kwargs):
        return inbox_changelist(super().get_changelist(request, **kwargs))

    def get_list_filter(self, request):
        return ('mailbox',) if Mailbox.objects.filter(is_active=True).count() > 1 else ()

    def get_search_results(self, request, queryset, search_term):
        return folders.search(queryset, search_term), False

    def get_ui_search_placeholder(self, request):
        return _('Search mail')

    def changelist_view(self, request, extra_context=None):
        folder = request.GET.get('folder')  # the old inbox's links (?folder=archive)
        if folder in folders.FOLDERS and VIEW_VAR not in request.GET:
            return HttpResponseRedirect(f'{request.path}?{urlencode({VIEW_VAR: folder})}')
        response = super().changelist_view(request, extra_context)
        context = getattr(response, 'context_data', None)
        if isinstance(context, dict) and 'ui_page' in context:
            context['title'] = folders.FOLDERS[folder_of(request)]  # the browser tab, as the title
        return response

    def ui_list_context(self, request, cl):
        found = super().ui_list_context(request, cl)
        folder = cl.ui_view.id if cl.ui_view is not None else folders.DEFAULT
        found['ui_page'] = replace(found['ui_page'], title=folders.FOLDERS[folder], primary=self.compose_action(request))
        found['empty_state'] = _('Nothing in %(folder)s.') % {'folder': folders.FOLDERS[folder]}
        found['ui_empty_text'] = {
            'inbox': _('Emails sent to the mailboxes arrive here.'),
            'drafts': _('Emails you save to finish later wait here.'),
            'sent': _('Emails you send show here, with whether they were delivered.'),
            'archive': _('Archived conversations wait here; a new email brings one back to the Inbox.'),
            'spam': _('Conversations reported as spam wait here.'),
        }[folder]
        return found

    def compose_action(self, request):
        if not request.user.has_perm('email.add_email'):
            return None
        return Action(_('Compose'), href=reverse('admin:email_thread_compose'), icon='edit', variant='primary', kbd='N',
                      attrs={'data-ui-primary': '', 'data-hotkey': 'n'})

    @display(description=_('People'))
    def people(self, obj):
        names = getattr(obj, 'row_names', '') or obj.mailbox.email
        if getattr(obj, 'row_to', False):
            names = _('To: %(names)s') % {'names': names}
        count = getattr(obj, 'row_count', 0)
        shown = format_html('{}{}', names, format_html(' <span class="font-normal text-text-3">{}</span>', count)
                            if count > 1 else '')
        if not obj.unread_count:
            return shown
        return format_html('<span class="inline-flex items-center gap-2 min-w-0"><span class="el-notif-dot">'
                           '<span class="el-sr">{}</span></span><span class="truncate">{}</span></span>', _('Unread'), shown)

    @display(description=_('Subject'))
    def conversation(self, obj):
        """The subject (bold while unread) and the start of the last email, cut to the line; a draft's mark before
        them, a paperclip after them."""
        weight = 'font-semibold' if obj.unread_count else 'font-normal'
        draft = format_html('<span class="shrink-0">{}</span>', pill('warning', _('Draft'))) if getattr(
            obj, 'row_draft', False) else ''
        files = format_html('<span class="shrink-0 inline-flex text-text-3" title="{0}">{1}<span class="el-sr">{0}</span>'
                            '</span>', _('Has attachments'), icon('paperclip', size=14)) if getattr(
            obj, 'row_files', False) else ''
        snippet = format_html(' <span class="text-text-3">– {}</span>', obj.snippet) if obj.snippet else ''
        return format_html('<span class="flex items-center gap-2 min-w-0">{}<span class="truncate"><span class="{}">{}'
                           '</span>{}</span>{}</span>', draft, weight, obj.subject or _('(no subject)'), snippet, files)

    @display(description=_('Date'), ordering='last_message_at')
    def date(self, obj):
        return obj.last_message_at

    # ------------------------------------------------------------ moves: the bulk bar, a row's "…", the header

    def get_actions(self, request):
        found = super().get_actions(request)
        found.pop('delete_selected', None)
        hidden = {
            'archive': {'archive', 'not_spam'},
            'spam': {'archive', 'report_spam', 'move_to_inbox'},
        }.get(folder_of(request), {'move_to_inbox', 'not_spam'})
        return {name: action for name, action in found.items() if name not in hidden}

    def _move_all(self, request, queryset, action):
        for thread in queryset:
            move(thread, action)
        count = len(queryset)
        self.message_user(request, ngettext('%(count)s conversation updated.', '%(count)s conversations updated.',
                                            count) % {'count': count})

    @admin.action(description=ARCHIVE, permissions=['change'])
    def archive(self, request, queryset):
        self._move_all(request, queryset, 'archive')

    @admin.action(description=MOVES['move_to_inbox'], permissions=['change'])
    def move_to_inbox(self, request, queryset):
        self._move_all(request, queryset, 'move_to_inbox')

    @admin.action(description=MOVES['spam'], permissions=['change'])
    def report_spam(self, request, queryset):
        self._move_all(request, queryset, 'spam')

    @admin.action(description=MOVES['not_spam'], permissions=['change'])
    def not_spam(self, request, queryset):
        self._move_all(request, queryset, 'not_spam')

    @admin.action(description=MOVES['read'], permissions=['change'])
    def mark_read(self, request, queryset):
        self._move_all(request, queryset, 'read')

    @admin.action(description=MOVES['unread'], permissions=['change'])
    def mark_unread(self, request, queryset):
        self._move_all(request, queryset, 'unread')

    def move_view(self, request, pk, action):
        """A move from a conversation's header or a row's "…" (a POST): back to where it came from, or, from the
        conversation itself, to its list (except the moves that keep it in view)."""
        thread = inbox.thread_or_404(request, pk, 'change_thread')
        if request.method != 'POST' or action not in MOVES:
            return HttpResponse(status=405, headers={'Allow': 'POST'})
        move(thread, action)
        page = reverse('admin:email_thread_change', args=(thread.pk,))
        back = inbox.safe_referer(request)
        if back and not back.startswith(page):
            return HttpResponseRedirect(back)
        if action in STAYS:
            return HttpResponseRedirect(back or page)
        filters = inbox.list_filters_of(back)
        return HttpResponseRedirect(self.list_url(filters) if filters else self.list_url(urlencode({VIEW_VAR: folders.DEFAULT})))

    @staticmethod
    def list_url(query: str = '') -> str:
        url = reverse('admin:email_thread_changelist')
        return f'{url}?{query}' if query else url

    # ------------------------------------------------------------ a conversation's page

    def change_view(self, request, object_id, form_url='', extra_context=None):
        """GET reads the conversation, the first time a person opens it (not the browser's prefetch of an unread
        one); POST keeps the old inbox's thread and email actions."""
        if request.method == 'POST' and request.POST.get('action') in inbox.EMAIL_ACTIONS:
            return inbox.email_action(request, self, object_id)
        if request.method == 'POST' and request.POST.get('action') in inbox.OLD_MOVES:
            return self.move_view(request, object_id, inbox.OLD_MOVES[request.POST['action']])
        thread = self.get_object(request, unquote(object_id)) if request.method == 'GET' else None
        if thread is not None and self.has_view_permission(request, thread):
            if is_speculation(request):
                if thread.unread_count:
                    return HttpResponse(status=503, headers={'Cache-Control': 'no-store'})
            else:
                request._email_unread = set(thread.emails.filter(direction=Direction.INCOMING, read_at=None)
                                            .values_list('pk', flat=True))
                threads.mark_read(thread)
        return super().change_view(request, object_id, form_url, extra_context)

    def get_ui_detail_title(self, request, obj):
        return obj.subject or _('(no subject)')

    def get_ui_detail_facts(self, request, obj):
        return []

    def get_ui_detail_badges(self, request, obj):
        if obj.is_spam:
            return [('danger', _('Spam'))]
        if obj.is_archived:
            return [('neutral', _('Archived'))]
        return []

    def get_ui_breadcrumbs(self, request, obj=None):
        """Back to the folder the person came from (its view, search and filters), else the one the conversation
        lives in."""
        filters = request.GET.get(inbox.LIST_FILTERS, '')
        came_from = inbox.view_of(filters)
        if came_from:
            return [Crumb(folders.FOLDERS[came_from], self.list_url(filters))]
        home = folders.home(obj) if obj is not None else folders.DEFAULT
        return [Crumb(folders.FOLDERS[home], self.list_url(urlencode({VIEW_VAR: home})))]

    def get_object_actions(self, request, obj):
        """Reply first; Archive (or Move to Inbox) and Report spam (or Not spam); then Mark as unread, Reply all and
        Forward under "More actions"."""
        found = []
        last = inbox.last_sent(obj)
        compose = reverse('admin:email_thread_compose')
        if last is not None and request.user.has_perm('email.add_email'):
            found.append(ObjectAction(pgettext_lazy('email action', 'Reply'), f'{compose}?reply={last.pk}',
                                      kind='primary', icon='reply', shortcut='R'))
        if self.has_change_permission(request, obj):
            def moving(action, icon_name, group=None):
                url = reverse('admin:email_thread_move', args=(obj.pk, action))
                return ObjectAction(MOVES[action], url, container='post', icon=icon_name, group=group)

            found.append(moving('move_to_inbox', 'move_to_inbox') if obj.is_archived and not obj.is_spam
                         else moving('not_spam', 'move_to_inbox') if obj.is_spam else moving('archive', 'archive'))
            if not obj.is_spam and obj.emails.filter(direction=Direction.INCOMING).exists():
                found.append(moving('spam', 'report'))  # only what others wrote can be spam
            found.append(moving('unread', 'mark_email_unread', group=_('Conversation')))
        if last is not None and request.user.has_perm('email.add_email'):
            group = _('Reply')
            if last.cc_emails or len(last.to_emails) > 1:
                found.append(ObjectAction(_('Reply all'), f'{compose}?reply={last.pk}&all=1', icon='replyall', group=group))
            if not last.is_private:
                found.append(ObjectAction(_('Forward'), f'{compose}?forward={last.pk}', icon='forward', group=group))
        return found

    def ui_record_context(self, request, obj, context):
        """The theme's record page with the conversation as its content: the cards in the main column; its details
        and its people in the rail."""
        found = super().ui_record_context(request, obj, context)
        people = self.people_rows(obj)
        found.update(
            ui_main_modules=[], ui_rail_modules=[], ui_key_facts=[], ui_details_rows=self.details_rows(request, obj),
            ui_detail_sections=[DetailSection(_('People'), people)] if people else [],
            ui_cards={'before': {}, 'end': [self.conversation_html(request, obj)], 'aside': []},
            # The browser tab: "<subject> | <folder> | <site>".
            title=folders.FOLDERS[folders.home(obj)], subtitle=obj.subject or _('(no subject)'),
        )
        return found

    def conversation_html(self, request, thread):
        return render_to_string('admin/email/inbox/conversation.html', inbox.conversation_context(
            request, thread, unread=getattr(request, '_email_unread', set())), request=request)

    def details_rows(self, request, thread):
        home = folders.home(thread)
        rows = [
            DetailRow(_('Folder'), folders.FOLDERS[home], href=self.list_url(urlencode({VIEW_VAR: home}))),
            DetailRow(_('Emails'), thread.emails.count()),
            DetailRow(_('Mailbox'), thread.mailbox.email, href=inbox.admin_link(
                'email_mailbox_change', thread.mailbox_id, request, 'email.view_mailbox')),
        ]
        if thread.contact_id:
            rows.append(DetailRow(_('Contact'), str(thread.contact), href=inbox.admin_link(
                'email_contact_change', thread.contact_id, request, 'email.view_contact')))
        if thread.last_message_at:
            rows.append(DetailRow(_('Last email'), inbox.when(thread.last_message_at)))
        rows.append(DetailRow(_('Started'), inbox.when(self.started_at(thread))))
        return rows

    @staticmethod
    def started_at(thread):
        """When the conversation's first email was received or sent (not when it was stored: synced mail is stored
        later); a conversation that is only a draft started when the draft was written."""
        sent = thread.emails.exclude(status=Status.DRAFT).annotate(at=Coalesce('received_at', 'sent_at', 'created_at'))
        first = sent.order_by('at').values_list('at', flat=True).first()
        return first or thread.emails.aggregate(first=Min('created_at'))['first'] or thread.created_at

    @staticmethod
    def people_rows(thread):
        """Everyone in the conversation but the mailbox, by the name their emails gave (else "Email")."""
        names = inbox.names_of(thread)
        mailbox = thread.mailbox.email.lower()
        return [DetailRow(names.get(address) or _('Email'), address, copy=True)
                for address in thread.participants if address.lower() != mailbox]
