"""The inbox's pages besides the theme's list and record page (admin/thread.py): a conversation's cards, the
composer, an email's own actions (send again, discard a draft), its delivery status and attachments.

Received content reaches the page only through safe_html (no scripts, styles or images) and files only
through `attachment`, which serves sniffed PNG/JPEG/GIF/WebP inline and everything else as a download.
"""
import uuid
from urllib.parse import parse_qs, urlsplit

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.defaultfilters import linebreaksbr, urlize
from django.template.response import TemplateResponse
from django.urls import NoReverseMatch, reverse
from django.utils import formats, timezone
from django.utils.http import url_has_allowed_host_and_scheme, urlencode
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _
from django.utils.translation import pgettext

from superapp.apps.admin_portal.ui.list_views import VIEW_VAR
from superapp.apps.admin_portal.ui.pages import Crumb, PageHeader

from ..forms import ComposeForm
from ..models import Attachment, Direction, Email, Kind, Mailbox, Sending, Status, Thread
from ..services import compose, folders, outbox, safe_html

EMAIL_ACTIONS = {'retry', 'discard'}
# The old inbox's POSTs to a conversation's page ("action=archive"): the moves they are now (admin/thread.py MOVES).
OLD_MOVES = {'archive': 'archive', 'unarchive': 'move_to_inbox', 'spam': 'spam', 'not_spam': 'not_spam',
             'read': 'read', 'unread': 'unread'}
LIST_FILTERS = '_changelist_filters'


def _require(request, permission: str):
    if not request.user.has_perm(f'email.{permission}'):
        raise PermissionDenied


def _uuid(value):
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


def thread_or_404(request, pk, permission: str = 'view_thread') -> Thread:
    _require(request, permission)
    return get_object_or_404(Thread.objects.select_related('mailbox'), pk=_uuid(pk))


def when(value) -> str:
    return formats.date_format(timezone.localtime(value), 'DATETIME_FORMAT') if value else ''


def admin_link(name: str, pk, request, permission: str) -> str:
    if not request.user.has_perm(permission):
        return ''
    try:
        return reverse(f'admin:{name}', args=(pk,))
    except NoReverseMatch:
        return ''


# ------------------------------------------------------------------------------------- where a move returns to

def safe_referer(request) -> str:
    """The page the request came from, when it is one of ours (path and query only)."""
    referer = request.META.get('HTTP_REFERER', '')
    if not referer or not url_has_allowed_host_and_scheme(referer, {request.get_host()}, require_https=request.is_secure()):
        return ''
    parts = urlsplit(referer)
    return f'{parts.path}?{parts.query}' if parts.query else parts.path


def list_filters_of(url: str) -> str:
    """The list's query a page was opened from: a conversation's `_changelist_filters`, else ""."""
    values = parse_qs(urlsplit(url or '').query).get(LIST_FILTERS)
    return values[0] if values else ''


def view_of(filters: str) -> str:
    """The folder a list query shows ("" when it names none)."""
    asked = (parse_qs(filters or '').get(VIEW_VAR) or [''])[0]
    return asked if asked in folders.FOLDERS else ''


# ------------------------------------------------------------------------------------------ a conversation's cards

def body_html(email_obj: Email) -> str:
    """The message as safe HTML: its text (links made clickable), else its cleaned HTML."""
    if email_obj.is_private:
        return ''
    written_here = email_obj.direction == Direction.OUTGOING and email_obj.body_html
    if email_obj.body_text and not written_here:
        text_as_html = linebreaksbr(urlize(email_obj.body_text, autoescape=True), autoescape=True)
        return mark_safe(safe_html.incoming(text_as_html))
    return mark_safe(safe_html.incoming(email_obj.body_html))


def _emails(thread: Thread):
    return (thread.emails.exclude(metadata__has_key='answers_forward_of').order_by('created_at')
            .select_related('mailbox').prefetch_related('attachments'))


def last_sent(thread: Thread) -> Email | None:
    """The newest email of the conversation that isn't a draft: the one Reply answers."""
    return _emails(thread).exclude(status=Status.DRAFT).order_by('-created_at').first()


def names_of(thread: Thread) -> dict[str, str]:
    """The people of a conversation by address, with the names their emails gave."""
    found = {}
    for address, name in thread.emails.exclude(from_name='').values_list('from_email', 'from_name'):
        found.setdefault(address.lower(), name)
    return found


def conversation_context(request, thread: Thread, unread=()) -> dict:
    """A card per email, the folded ones on one line (Gmail opens the newest, the unread ones, drafts and failed
    sends), and the reply band under the last one."""
    from ..services import threads  # noqa: PLC0415

    emails = list(_emails(thread))
    sent = [item for item in emails if item.status != Status.DRAFT]
    last = sent[-1] if sent else None
    can_reply = request.user.has_perm('email.add_email')
    names = {item.from_email.lower(): item.from_name for item in emails if item.from_name}
    states = dict(Status.choices)
    # Whom Reply answers: the sender of the last email, or, when we wrote it, the first person we wrote to.
    answered = (last.from_email if last.is_incoming else (last.to_emails or [''])[0]) if last else ''
    return {
        'thread': thread,
        'status_url': reverse('admin:email_thread_status', args=(thread.pk,)),
        'email_url': reverse('admin:email_thread_email', args=(thread.pk,)),
        'can_reply': can_reply,
        'reply_to_email': last if can_reply else None,
        'reply_all': bool(last and (last.cc_emails or len(last.to_emails) > 1)),
        'reply_name': names.get(answered.lower()) or answered,
        'items': [{
            'email': item, 'body': body_html(item), 'snippet': threads.snippet(item),
            'delivery': [(address, state, states.get(state.get('status'), state.get('status')))
                         for address, state in sorted(item.delivery.items())],
            'name': item.from_name or item.from_email,
            'when': item.received_at or item.sent_at or item.created_at,
            'status_label': outbox.status_label(item), 'waiting': not item.is_incoming and outbox.on_its_way(item),
            'open': item is last or item.pk in unread or item.status in (Status.DRAFT, Status.FAILED),
            'files': list(item.attachments.all()),
        } for item in emails],
    }


def email_action(request, model_admin, pk):
    """An email's own buttons on its card: Send again (a failed one) and Discard (a draft)."""
    thread = thread_or_404(request, pk)
    _require(request, 'add_email')
    if request.method != 'POST':
        return redirect(reverse('admin:email_thread_change', args=(thread.pk,)))
    email_obj = get_object_or_404(Email, pk=_uuid(request.POST.get('email')), thread=thread)
    action = request.POST.get('action')
    if action == 'retry' and email_obj.status == Status.FAILED:
        try:
            outbox.send_later(email_obj)
        except ValueError as error:
            messages.error(request, _('Not sent: %(error)s') % {'error': error})
        return redirect(_at_email(email_obj))
    if action == 'discard' and email_obj.status == Status.DRAFT:
        email_obj.delete()
        messages.success(request, _('Draft discarded.'))
    return redirect(reverse('admin:email_thread_change', args=(thread.pk,)))


def _at_email(email_obj) -> str:
    return f"{reverse('admin:email_thread_change', args=(email_obj.thread_id,))}#m-{email_obj.pk}"


def thread_status(request, model_admin, pk):
    """Where the conversation's sent emails are, for the page's "Sending…" indicator."""
    _require(request, 'view_thread')
    emails = (Email.objects.filter(thread_id=pk, direction=Direction.OUTGOING).exclude(status=Status.DRAFT)
              .select_related('mailbox'))
    response = JsonResponse({'emails': [
        {'id': str(item.pk), 'status': item.status, 'label': outbox.status_label(item), 'waiting': outbox.on_its_way(item)}
        for item in emails
    ]})
    response['Cache-Control'] = 'no-store'
    return response


# ---------------------------------------------------------------------------------------------------- the composer

def _list_url(folder: str = folders.DEFAULT) -> str:
    return f"{reverse('admin:email_thread_changelist')}?{urlencode({VIEW_VAR: folder})}"


def _initial(request) -> compose.Values:
    parent = Email.objects.filter(pk=_uuid(request.GET.get('reply') or request.GET.get('forward'))).first()
    if parent is not None and request.GET.get('forward'):
        return compose.forward(parent)
    if parent is not None:
        return compose.reply(parent, reply_all=request.GET.get('all') == '1')
    mailboxes = Mailbox.objects.filter(is_active=True)
    return compose.Values(mailbox=mailboxes.filter(is_default=True).first() or mailboxes.first())


def _crumbs(values, draft) -> list[Crumb]:
    """The composer's way back: a reply's or a forward's conversation, a draft's folder, else the Inbox."""
    thread = values.parent.thread if values.parent is not None and values.parent.thread_id else None
    if thread is not None:
        home = folders.home(thread)
        return [Crumb(folders.FOLDERS[home], _list_url(home)),
                Crumb(str(thread), reverse('admin:email_thread_change', args=(thread.pk,)))]
    folder = 'drafts' if draft is not None else folders.DEFAULT
    return [Crumb(folders.FOLDERS[folder], _list_url(folder))]


def compose_view(request, model_admin, draft_id=None):
    _require(request, 'add_email')
    draft = get_object_or_404(Email, pk=draft_id, status=Status.DRAFT) if draft_id else None
    if draft is not None:
        values = compose.Values(mailbox=draft.mailbox, to=draft.to_emails, cc=draft.cc_emails, bcc=draft.bcc_emails,
                                subject=draft.subject, html=draft.body_html, kind=draft.kind, parent=draft.parent)
    else:
        values = _initial(request)
    if values.mailbox is None:
        messages.error(request, _('Add a mailbox first.'))
        return redirect(reverse('admin:email_mailbox_add'))

    form = ComposeForm(request.POST or None, request.FILES or None, initial={
        'mailbox': values.mailbox, 'to': ', '.join(values.to), 'cc': ', '.join(values.cc),
        'bcc': ', '.join(values.bcc), 'subject': values.subject, 'body': values.html, 'kind': values.kind,
    })
    form.fields['mailbox'].queryset = Mailbox.objects.filter(is_active=True, sending__in=Sending.values)
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'discard':
            if draft is not None:
                draft.delete()
            return redirect(_list_url('drafts'))
        if form.is_valid():
            data = form.cleaned_data
            values = compose.Values(
                mailbox=data['mailbox'], to=data['to'], cc=data['cc'], bcc=data['bcc'], subject=data['subject'],
                html=data['body'], kind=values.kind, parent=values.parent,
            )
            remove = [pk for pk in map(_uuid, request.POST.getlist('remove_attachment')) if pk]
            draft = compose.save(draft, values, uploads=data['files'], remove_ids=remove)
            if action == 'send':
                try:
                    outbox.send_later(draft)
                except ValueError as error:
                    messages.error(request, _('Not sent: %(error)s') % {'error': error})
                    return redirect(reverse('admin:email_thread_compose_draft', args=(draft.pk,)))
                return redirect(_at_email(draft))  # the conversation, where it shows "Sending…" until delivered
            messages.success(request, _('Draft saved.'))
            return redirect(reverse('admin:email_thread_compose_draft', args=(draft.pk,)))
    title = {
        Kind.REPLY: pgettext('email action', 'Reply'), Kind.REPLY_ALL: _('Reply all'), Kind.FORWARD: _('Forward'),
    }.get(values.kind, _('New email'))
    crumbs = _crumbs(values, draft)
    return TemplateResponse(request, 'admin/email/inbox/compose.html', {
        **model_admin.admin_site.each_context(request), 'opts': Thread._meta, 'title': title,
        'ui_page': PageHeader(title=title, crumbs=crumbs),
        'form': form, 'draft': draft, 'parent': values.parent, 'close_url': crumbs[-1].href,
        'editor_html': mark_safe(safe_html.composed(form['body'].value() or '')),
        'attachments': list(draft.attachments.all()) if draft else [],
        'many_mailboxes': form.fields['mailbox'].queryset.count() > 1,
    })


def attachment(request, model_admin, pk):
    _require(request, 'view_thread')
    item = get_object_or_404(Attachment.objects.select_related('email'), pk=pk)
    if item.email.is_private:
        raise Http404
    inline = request.GET.get('inline') == '1' and bool(item.image_type)
    response = FileResponse(
        item.file.open('rb'), as_attachment=not inline, filename=item.filename,
        content_type=item.image_type if inline else 'application/octet-stream',
    )
    response['X-Content-Type-Options'] = 'nosniff'
    response['Content-Security-Policy'] = "default-src 'none'; sandbox"
    response['Cross-Origin-Resource-Policy'] = 'same-origin'
    response['Cache-Control'] = 'private, max-age=3600'
    return response
