"""The inbox in the admin: folders, a conversation, the composer and attachments.

Received content reaches the page only through safe_html (no scripts, styles or images) and files only
through `attachment`, which serves sniffed PNG/JPEG/GIF/WebP inline and everything else as a download.
"""
import uuid

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import FileResponse, Http404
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
    'unread': {},
}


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


def body_html(email_obj: Email) -> str:
    """The message as safe HTML: its text (links made clickable), else its cleaned HTML."""
    if email_obj.is_private:
        return ''
    written_here = email_obj.direction == Direction.OUTGOING and email_obj.body_html
    if email_obj.body_text and not written_here:
        text_as_html = linebreaksbr(urlize(email_obj.body_text, autoescape=True), autoescape=True)
        return mark_safe(safe_html.incoming(text_as_html))
    return mark_safe(safe_html.incoming(email_obj.body_html))


def thread_list(request, model_admin):
    _require(request, 'view_thread')
    folder = request.GET.get('folder') if request.GET.get('folder') in folders.FOLDERS else 'inbox'
    mailbox_list = list(Mailbox.objects.filter(is_active=True))
    mailbox = next((item for item in mailbox_list if item.pk == _uuid(request.GET.get('mailbox'))), None)
    search = request.GET.get('q', '').strip()[:200]
    page = Paginator(folders.threads(folder, mailbox, search), PAGE_SIZE).get_page(request.GET.get('page'))
    for thread in page:
        others = [address for address in thread.participants if address != thread.mailbox.email.lower()]
        thread.people = ', '.join(others[:3]) + (' …' if len(others) > 3 else '')
    counts = folders.counts(mailbox)
    return TemplateResponse(request, 'admin/email/inbox/list.html', _context(
        request, model_admin, title=folders.FOLDERS[folder], folder=folder, page=page, search=search,
        folders=[(key, label, counts.get(key)) for key, label in folders.FOLDERS.items()],
        mailboxes=mailbox_list, mailbox=mailbox, can_compose=request.user.has_perm('email.add_email'),
    ))


def _thread_action(request, thread: Thread, action: str):
    _require(request, 'change_thread')
    if action == 'unread':
        threads.mark_unread(thread)
    for field, value in THREAD_ACTIONS[action].items():
        setattr(thread, field, value)
    thread.save(update_fields=['is_archived', 'is_spam', 'updated_at'])
    return redirect(_list_url())


def _email_action(request, thread: Thread, action: str):
    _require(request, 'add_email')
    email_obj = get_object_or_404(Email, pk=_uuid(request.POST.get('email')), thread=thread)
    if action == 'retry' and email_obj.status == Status.FAILED:
        try:
            outbox.deliver(email_obj)
            messages.success(request, _('Sent.'))
        except Exception as error:
            messages.error(request, _('Not sent: %(error)s') % {'error': error})
    elif action == 'discard' and email_obj.status == Status.DRAFT:
        email_obj.delete()
        messages.success(request, _('Draft discarded.'))
    return redirect(reverse('admin:email_thread_change', args=(thread.pk,)))


def thread_detail(request, model_admin, object_id):
    _require(request, 'view_thread')
    thread = get_object_or_404(Thread.objects.select_related('mailbox'), pk=_uuid(object_id))
    if request.method == 'POST':
        action = request.POST.get('action', '')
        if action in THREAD_ACTIONS:
            return _thread_action(request, thread, action)
        return _email_action(request, thread, action)
    threads.mark_read(thread)
    emails = list(thread.emails.exclude(metadata__has_key='answers_forward_of')
                  .order_by('created_at').prefetch_related('attachments'))
    return TemplateResponse(request, 'admin/email/inbox/thread.html', _context(
        request, model_admin, title=str(thread), thread=thread, list_url=_list_url(),
        items=[{'email': item, 'body': body_html(item), 'delivery': sorted(item.delivery.items())} for item in emails],
        can_reply=request.user.has_perm('email.add_email'), can_change=request.user.has_perm('email.change_thread'),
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
                    outbox.send_draft(draft)
                except Exception as error:
                    messages.error(request, _('Not sent: %(error)s') % {'error': error})
                    return redirect(reverse('admin:email_thread_compose_draft', args=(draft.pk,)))
                messages.success(request, _('Sent.'))
                return redirect(reverse('admin:email_thread_change', args=(draft.thread_id,)))
            messages.success(request, _('Draft saved.'))
            return redirect(reverse('admin:email_thread_compose_draft', args=(draft.pk,)))
    title = {Kind.REPLY: _('Reply'), Kind.REPLY_ALL: _('Reply all'), Kind.FORWARD: _('Forward')}.get(values.kind, _('New email'))
    return TemplateResponse(request, 'admin/email/inbox/compose.html', _context(
        request, model_admin, title=title, form=form, draft=draft, parent=values.parent,
        editor_html=mark_safe(safe_html.composed(form['body'].value() or '')),
        attachments=list(draft.attachments.all()) if draft else [], list_url=_list_url(),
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
