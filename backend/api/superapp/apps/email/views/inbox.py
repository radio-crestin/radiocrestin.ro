"""The inbox in the admin: folders, a conversation, the composer and attachments.

Received content reaches the page only through safe_html (no scripts, styles or images) and files only
through `attachment`, which serves sniffed PNG/JPEG/GIF/WebP inline and everything else as a download.
"""
import uuid
from collections import defaultdict

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.defaultfilters import linebreaksbr, urlize
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _

from ..forms import ComposeForm
from ..models import Attachment, Direction, Email, Kind, Mailbox, Sending, Status, Thread
from ..services import compose, folders, outbox, safe_html, threads

PAGE_SIZE = 50
THREAD_ACTIONS = {
    'archive': {'is_archived': True},
    'unarchive': {'is_archived': False, 'is_spam': False},
    'spam': {'is_spam': True},
    'not_spam': {'is_spam': False, 'is_archived': False},
    'read': {},
    'unread': {},
}
FOLDER_ICONS = {'inbox': 'inbox', 'drafts': 'draft', 'sent': 'send', 'archive': 'archive', 'spam': 'report'}


def _require(request, permission: str):
    if not request.user.has_perm(f'email.{permission}'):
        raise PermissionDenied


def _uuid(value):
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


def _context(request, model_admin, **extra) -> dict:
    return {**model_admin.admin_site.each_context(request), 'opts': Thread._meta, **extra}


def _list_url(folder: str = 'inbox') -> str:
    return f"{reverse('admin:email_thread_changelist')}?folder={folder}"


def _folder(request, default: str = 'inbox') -> str:
    return request.GET.get('folder') if request.GET.get('folder') in folders.FOLDERS else default


def _rail(request, folder: str, mailbox=None) -> dict:
    """The left column of every inbox page: Compose, the folders with their counts, the mailboxes."""
    counts = folders.counts(mailbox)
    return {
        'folder': folder, 'mailbox': mailbox, 'mailboxes': list(Mailbox.objects.filter(is_active=True)),
        'folders': [(key, label, counts.get(key), FOLDER_ICONS[key]) for key, label in folders.FOLDERS.items()],
        'can_compose': request.user.has_perm('email.add_email'),
        'can_change': request.user.has_perm('email.change_thread'),
    }


def _apply(thread: Thread, action: str) -> None:
    if action == 'read':
        threads.mark_read(thread)
        return
    if action == 'unread':
        threads.mark_unread(thread)
        return
    for field, value in THREAD_ACTIONS[action].items():
        setattr(thread, field, value)
    thread.save(update_fields=['is_archived', 'is_spam', 'updated_at'])


def _summaries(page) -> None:
    """What a row shows: who wrote (names, "me" for us), how many emails, a draft, files."""
    ids = [thread.pk for thread in page]
    rows = (Email.objects.filter(thread_id__in=ids).exclude(metadata__has_key='answers_forward_of')
            .order_by('created_at').values('thread_id', 'direction', 'status', 'from_name', 'from_email'))
    with_files = set(Attachment.objects.filter(email__thread_id__in=ids, is_inline=False)
                     .values_list('email__thread_id', flat=True))
    by_thread = defaultdict(list)
    for row in rows:
        by_thread[row['thread_id']].append(row)
    for thread in page:
        emails = by_thread[thread.pk]
        sent = [row for row in emails if row['status'] != Status.DRAFT]
        names = []
        for row in sent:
            name = _('me') if row['direction'] == Direction.OUTGOING else (row['from_name'] or row['from_email'])
            if name not in names:
                names.append(name)
        thread.senders = ', '.join(names[-3:]) or thread.mailbox.email
        thread.count = len(sent)
        thread.has_draft = len(sent) < len(emails)
        thread.has_files = thread.pk in with_files


def body_html(email_obj: Email) -> str:
    """The message as safe HTML: its text (links made clickable), else its cleaned HTML."""
    if email_obj.is_private:
        return ''
    written_here = email_obj.direction == Direction.OUTGOING and email_obj.body_html
    if email_obj.body_text and not written_here:
        text_as_html = linebreaksbr(urlize(email_obj.body_text, autoescape=True), autoescape=True)
        return mark_safe(safe_html.incoming(text_as_html))
    return mark_safe(safe_html.incoming(email_obj.body_html))


def _list_action(request):
    """The toolbar on the checked rows, or a row's own quick button ("archive:<id>"); back to the same page."""
    _require(request, 'change_thread')
    action, _sep, one = request.POST.get('quick', '').partition(':')
    if not action:
        action = request.POST.get('action', '')
    ids = [one] if one else request.POST.getlist('thread')
    if action in THREAD_ACTIONS:
        for thread in Thread.objects.filter(pk__in=[pk for pk in map(_uuid, ids) if pk]):
            _apply(thread, action)
    return redirect(request.get_full_path())


def thread_list(request, model_admin):
    _require(request, 'view_thread')
    if request.method == 'POST':
        return _list_action(request)
    folder = _folder(request)
    mailbox = Mailbox.objects.filter(is_active=True, pk=_uuid(request.GET.get('mailbox'))).first()
    search = request.GET.get('q', '').strip()[:200]
    page = Paginator(folders.threads(folder, mailbox, search), PAGE_SIZE).get_page(request.GET.get('page'))
    _summaries(page)
    return TemplateResponse(request, 'admin/email/inbox/list.html', _context(
        request, model_admin, title=folders.FOLDERS[folder], page=page, search=search, **_rail(request, folder, mailbox),
    ))


def _thread_action(request, thread: Thread, action: str):
    _require(request, 'change_thread')
    _apply(thread, action)
    return redirect(_list_url(_folder(request)))


def _email_action(request, thread: Thread, action: str):
    _require(request, 'add_email')
    email_obj = get_object_or_404(Email, pk=_uuid(request.POST.get('email')), thread=thread)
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


def thread_detail(request, model_admin, object_id):
    _require(request, 'view_thread')
    thread = get_object_or_404(Thread.objects.select_related('mailbox'), pk=_uuid(object_id))
    if request.method == 'POST':
        action = request.POST.get('action', '')
        if action in THREAD_ACTIONS:
            return _thread_action(request, thread, action)
        return _email_action(request, thread, action)
    unread = set(thread.emails.filter(direction=Direction.INCOMING, read_at=None).values_list('pk', flat=True))
    threads.mark_read(thread)  # opening a conversation reads it
    emails = list(thread.emails.exclude(metadata__has_key='answers_forward_of')
                  .order_by('created_at').select_related('mailbox').prefetch_related('attachments'))
    sent = [item for item in emails if item.status != Status.DRAFT]
    last = sent[-1] if sent else None
    home = 'spam' if thread.is_spam else 'archive' if thread.is_archived else 'inbox'
    folder = _folder(request, home)
    return TemplateResponse(request, 'admin/email/inbox/thread.html', _context(
        request, model_admin, title=str(thread), thread=thread, list_url=_list_url(folder),
        thread_folder=folders.FOLDERS[home], reply_to_email=last, **_rail(request, folder),
        items=[{
            'email': item, 'body': body_html(item), 'delivery': sorted(item.delivery.items()),
            'snippet': threads.snippet(item), 'name': item.from_name or item.from_email,
            'status_label': outbox.status_label(item), 'waiting': not item.is_incoming and outbox.on_its_way(item),
            # Gmail opens the newest email, the unread ones, drafts and failed sends; the rest fold to one line.
            'open': item is last or item.pk in unread or item.status in (Status.DRAFT, Status.FAILED),
        } for item in emails],
        can_reply=request.user.has_perm('email.add_email'),
    ))


def _initial(request) -> compose.Values:
    parent = Email.objects.filter(pk=_uuid(request.GET.get('reply') or request.GET.get('forward'))).first()
    if parent is not None and request.GET.get('forward'):
        return compose.forward(parent)
    if parent is not None:
        return compose.reply(parent, reply_all=request.GET.get('all') == '1')
    mailboxes = Mailbox.objects.filter(is_active=True)
    return compose.Values(mailbox=mailboxes.filter(is_default=True).first() or mailboxes.first())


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
    title = {Kind.REPLY: _('Reply'), Kind.REPLY_ALL: _('Reply all'), Kind.FORWARD: _('Forward')}.get(values.kind, _('New email'))
    return TemplateResponse(request, 'admin/email/inbox/compose.html', _context(
        request, model_admin, title=title, form=form, draft=draft, parent=values.parent,
        editor_html=mark_safe(safe_html.composed(form['body'].value() or '')),
        attachments=list(draft.attachments.all()) if draft else [], list_url=_list_url(),
        many_mailboxes=form.fields['mailbox'].queryset.count() > 1, **_rail(request, 'drafts' if draft else ''),
    ))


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
