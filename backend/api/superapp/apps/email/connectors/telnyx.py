"""Telnyx Email: sends through POST /email_messages, receives from the mailbox's Telnyx inbox.

TELNYX_API_KEY authorizes the calls; TELNYX_PUBLIC_KEY checks the webhooks' Ed25519 signatures.
TELNYX_API_URL sends the calls to a proxy that takes Telnyx's own (and has its own key) instead.
Bodies and attachments of received mail are fetched only over https from Telnyx's own hosts, without
following redirects and up to a size limit: an email can't make the server fetch anything else.
"""
import base64
import logging
import time
from urllib.parse import urlsplit

import requests
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from django.conf import settings
from django.utils.dateparse import parse_datetime

from .base import (
    MAX_ATTACHMENT_BYTES, MAX_BODY_CHARS, Candidate, ConnectorError, InboundAttachment, InboundMessage,
    SendResult, is_automatic, within_limits,
)

logger = logging.getLogger(__name__)

TELNYX_API = 'https://api.telnyx.com/v2'
TIMEOUT = 20
# Telnyx's documented hosts, and the storage that serves inbox bodies (us-east-1.telnyxcloudstorage.com).
CONTENT_HOSTS = ('telnyx.com', 'telnyxstorage.com', 'telnyxcloudstorage.com')
SIGNATURE_TOLERANCE_SECONDS = 300
RETRY_AFTER_SECONDS = 2
SYNC_OVERLAP_SECONDS = 600
MAX_PAGES = 20
SPAM_LABELS = {'spam', 'telnyx:spam'}


def _api_key() -> str:
    key = getattr(settings, 'TELNYX_API_KEY', '')
    if not key:
        raise ConnectorError('TELNYX_API_KEY is not set')
    return key


def _api_url() -> str:
    """Where the calls go: TELNYX_API_URL, else Telnyx. Only https: every call carries the key."""
    url = (getattr(settings, 'TELNYX_API_URL', '') or TELNYX_API).strip().rstrip('/')
    parts = urlsplit(url)
    if parts.scheme != 'https' or not parts.hostname:
        raise ConnectorError('TELNYX_API_URL must be an https:// address')
    return url


def request(method: str, path: str, *, json=None, params=None, headers=None) -> dict:
    """One Telnyx API call; a 5xx is tried once more (sends carry an Idempotency-Key, so never twice)."""
    for attempt in range(2):
        response = requests.request(
            method, f'{_api_url()}{path}', json=json, params=params, timeout=TIMEOUT, allow_redirects=False,
            headers={'Authorization': f'Bearer {_api_key()}', 'Accept': 'application/json', **(headers or {})},
        )
        if response.status_code < 500 or attempt:
            break
        time.sleep(RETRY_AFTER_SECONDS)
    if response.status_code >= 300:  # a redirect too: it is not followed, so nothing was sent
        raise ConnectorError(f'Telnyx {method} {path}: {response.status_code} {response.text[:500]}')
    return response.json() if response.content else {}


def _pages(path: str, params: dict, cursor_param: str):
    params = dict(params)
    for _page in range(MAX_PAGES):
        body = request('GET', path, params=params)
        yield from body.get('data') or []
        cursor = (body.get('meta') or {}).get('page_cursor')
        if not cursor:
            return
        params[cursor_param] = cursor


# Webhooks ----------------------------------------------------------------------------------------------

def signature_is_valid(raw_body: bytes, signature: str, timestamp: str, public_key: str, now: float | None = None) -> bool:
    """Telnyx signs `{timestamp}|{body}` with Ed25519; old timestamps are refused so a capture can't be replayed."""
    try:
        signed_at = int(timestamp)
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key))
        if abs((now or time.time()) - signed_at) > SIGNATURE_TOLERANCE_SECONDS:
            return False
        key.verify(base64.b64decode(signature), f'{timestamp}|'.encode() + raw_body)
    except (InvalidSignature, ValueError, TypeError):
        return False
    return True


# Sending -----------------------------------------------------------------------------------------------

def _address(email: str, name: str = '') -> dict:
    return {'email': email, 'name': name} if name else {'email': email}


def _attachments(email_obj) -> list[dict]:
    return _files(email_obj.attachments.all())


def _files(attachments) -> list[dict]:
    items = []
    for attachment in attachments:
        with attachment.file.open('rb') as handle:
            content = base64.b64encode(handle.read()).decode()
        item = {
            'filename': attachment.filename,
            'content_type': attachment.content_type or 'application/octet-stream',
            'content': content,
            'disposition': 'inline' if attachment.is_inline else 'attachment',
        }
        if attachment.content_id:
            item['content_id'] = attachment.content_id
        items.append(item)
    return items


def _content(email_obj) -> dict:
    """Recipients, subject, bodies and files, as both a send and a reply draft take them."""
    body = {
        'to': [_address(address) for address in email_obj.to_emails],
        'subject': email_obj.subject,
        'text_body': email_obj.body_text,
        'metadata': {'email_id': str(email_obj.id)},
    }
    for key, addresses in (('cc', email_obj.cc_emails), ('bcc', email_obj.bcc_emails)):
        if addresses:
            body[key] = [_address(address) for address in addresses]
    if email_obj.reply_to_emails:
        body['reply_to'] = email_obj.reply_to_emails[0]
    if email_obj.body_html:
        body['html_body'] = email_obj.body_html
    attachments = _attachments(email_obj)
    if attachments:
        body['attachments'] = attachments
    return body


def received_through_telnyx(email_obj) -> bool:
    return (email_obj.direction == 'incoming' and email_obj.mailbox.receiving == 'telnyx'
            and bool(email_obj.provider_id) and not email_obj.provider_id.startswith('imap:'))


def message_body(email_obj) -> dict:
    """POST /email_messages: a new email, a forward, or a reply to one sent from here (threaded by Telnyx)."""
    body = {'from': _address(email_obj.from_email, email_obj.from_name), **_content(email_obj)}
    custom = {name: value for name, value in (email_obj.headers or {}).items() if name.lower().startswith('x-')}
    if custom:
        body['headers'] = custom
    parent = email_obj.parent
    if parent is not None and parent.provider_id and parent.direction == 'outgoing':
        if email_obj.kind == 'forward':
            body['forward_of_message_id'] = parent.provider_id
        else:
            body['in_reply_to_message_id'] = parent.provider_id
            body['reply_to_all'] = email_obj.kind == 'reply_all'
    return body


def _message_id(data: dict, sender: str) -> tuple[str, str]:
    """Telnyx's id for a sent email and the Message-ID it gave it: <its id@the sender's domain>."""
    provider_id = str((data.get('data') or {}).get('id') or '')
    return provider_id, f'<{provider_id}@{sender.rpartition("@")[2]}>' if provider_id else ''


def _sent(email_obj, data: dict) -> SendResult:
    """Recording the Message-ID Telnyx chose lets replies find their thread."""
    provider_id, message_id = _message_id(data, email_obj.from_email)
    return SendResult(provider_id=provider_id, message_id=message_id)


def _send_reply_draft(email_obj, parent) -> SendResult:
    """A reply to received mail: Telnyx's reply draft carries its In-Reply-To and References (headers set on a
    plain send are replaced), with Cc, Bcc and files as written here."""
    # The inbox the parent arrived in (hello@… for catch-all mail); the reply still comes from the mailbox.
    inbox = (parent.metadata or {}).get('provider_inbox_id') or inbox_id(email_obj.mailbox)
    body = {'from_email': email_obj.from_email, **_content(email_obj)}
    if email_obj.from_name:
        body['from_name'] = email_obj.from_name
    key = {'Idempotency-Key': str(email_obj.id)}  # one key for both ways out: the same reply never goes twice
    draft = None
    try:
        draft = request('POST', f'/email_inboxes/{inbox}/messages/{parent.provider_id}/drafts', json=body)['data']
        sent = request('POST', f'/email_inboxes/{inbox}/drafts/{draft["id"]}/send', headers=key)
    except ConnectorError as error:
        # Refused, so nothing was sent: the parent's inbox is gone or isn't this mailbox's any more (an address
        # retired), or a proxy refuses this inbox or this draft. Send it unthreaded; the next reply tries again.
        if ' 403 ' not in str(error) and (draft or ' 404 ' not in str(error)):
            raise
        logger.warning('Reply %s to %s in inbox %s refused, sending it unthreaded: %s',
                       email_obj.id, parent.provider_id, inbox, error)
        if draft:
            _delete_draft(inbox, draft['id'])
        sent = request('POST', '/email_messages', json=message_body(email_obj), headers=key)
    return _sent(email_obj, sent)


def _delete_draft(inbox: str, draft_id: str) -> None:
    """Best effort: a draft left behind must not stop the reply."""
    try:
        request('DELETE', f'/email_inboxes/{inbox}/drafts/{draft_id}')
    except (ConnectorError, requests.RequestException) as error:
        logger.warning('Draft %s in inbox %s not deleted: %s', draft_id, inbox, error)


def send(email_obj) -> SendResult:
    parent = email_obj.parent
    if parent is not None and email_obj.kind != 'forward' and received_through_telnyx(parent):
        return _send_reply_draft(email_obj, parent)
    body = message_body(email_obj)
    try:
        data = request('POST', '/email_messages', json=body, headers={'Idempotency-Key': str(email_obj.id)})
    except ConnectorError as error:
        # A parent Telnyx doesn't know (another account, an old message): send it unthreaded.
        threading = {'in_reply_to_message_id', 'forward_of_message_id', 'reply_to_all'}
        if ' 404 ' not in str(error) or not threading & body.keys():
            raise
        logger.warning('Telnyx did not find the parent of %s; sending it unthreaded', email_obj.id)
        body = {key: value for key, value in body.items() if key not in threading}
        data = request('POST', '/email_messages', json=body, headers={'Idempotency-Key': f'{email_obj.id}-1'})
    return _sent(email_obj, data)


def send_copy(copy) -> str:
    """POST /email_messages for a message that is not kept (a forward); the Message-ID Telnyx gave it."""
    body = {
        'from': _address(copy.mailbox.email, copy.mailbox.name), 'to': [_address(address) for address in copy.to],
        'subject': copy.subject, 'text_body': copy.text, 'html_body': copy.html,
    }
    files = _files(copy.attachments)
    if files:
        body['attachments'] = files
    data = request('POST', '/email_messages', json=body, headers={'Idempotency-Key': copy.key} if copy.key else None)
    return _message_id(data, copy.mailbox.email)[1]


# Receiving ---------------------------------------------------------------------------------------------

def inbox_id(mailbox) -> str:
    if mailbox.telnyx_inbox_id:
        return mailbox.telnyx_inbox_id
    for inbox in _pages('/email_inboxes', {'page_size': 250}, 'page_cursor'):
        if str(inbox.get('address', '')).lower() == mailbox.email.lower():
            mailbox.telnyx_inbox_id = inbox['id']
            mailbox.save(update_fields=['telnyx_inbox_id', 'updated_at'])
            return inbox['id']
    raise ConnectorError(f'Telnyx has no inbox for {mailbox.email}')


def inboxes(mailbox) -> list[str]:
    """The inboxes a mailbox receives: its own, and every inbox on its domain that is no other mailbox's
    (Telnyx's catch-all makes one for each new address, hello@, info@…)."""
    from ..models import Mailbox
    own = inbox_id(mailbox)
    others = set(Mailbox.objects.exclude(pk=mailbox.pk).values_list('email', flat=True))
    others = {address.lower() for address in others}
    found = [own]
    for inbox in _pages('/email_inboxes', {'page_size': 250}, 'page_cursor'):
        address = str(inbox.get('address', '')).lower()
        if inbox.get('id') and inbox['id'] != own and address.endswith(f'@{mailbox.domain}') and address not in others:
            found.append(str(inbox['id']))
    return found


def is_content_url(url: str) -> bool:
    parts = urlsplit(url or '')
    host = (parts.hostname or '').lower()
    return (parts.scheme == 'https' and not parts.username and not parts.password
            and any(host == allowed or host.endswith('.' + allowed) for allowed in CONTENT_HOSTS))


def download(url: str, limit: int) -> bytes:
    """Bytes from a Telnyx content URL, at most `limit` of them; anything else is refused."""
    if not is_content_url(url):
        raise ConnectorError(f'refused to fetch email content from {urlsplit(url or "").hostname!r}')
    # The key belongs to the API's own host: a proxy's key never goes to Telnyx.
    own_host = urlsplit(url).hostname == urlsplit(_api_url()).hostname
    headers = {'Authorization': f'Bearer {_api_key()}'} if own_host else {}
    with requests.get(url, headers=headers, timeout=TIMEOUT, allow_redirects=False, stream=True) as response:
        if response.status_code != 200:
            raise ConnectorError(f'Telnyx content: {response.status_code}')
        chunks, size = [], 0
        for chunk in response.iter_content(64 * 1024):
            size += len(chunk)
            if size > limit:
                raise ConnectorError('email content above the size limit')
            chunks.append(chunk)
    return b''.join(chunks)


def _body(record: dict, kind: str) -> str:
    inline = record.get(f'{kind}_body')
    if isinstance(inline, str) and inline:
        return inline[:MAX_BODY_CHARS]
    url = record.get(f'{kind}_body_url')
    if not url:
        return ''
    if not is_content_url(url):
        logger.warning('Email body URL on %r refused', urlsplit(url).hostname)
        return ''
    return download(url, MAX_BODY_CHARS * 4).decode('utf-8', 'replace')[:MAX_BODY_CHARS]


def _attachment(item: dict, inline: bool) -> InboundAttachment | None:
    name = str(item.get('filename') or 'attachment')[:255]
    try:
        content = download(str(item.get('url') or ''), MAX_ATTACHMENT_BYTES)
    except ConnectorError as error:
        logger.warning('Attachment %r not downloaded: %s', name, error)
        return None
    return InboundAttachment(
        filename=name, content_type=str(item.get('content_type') or ''), content=content,
        content_id=str(item.get('content_id') or '').strip('<> '),
        is_inline=inline or item.get('disposition') == 'inline',
    )


def _emails(value) -> list[str]:
    items = value if isinstance(value, list) else [value] if value else []
    return [str(item.get('email') if isinstance(item, dict) else item) for item in items]


def message_from_record(record: dict, inbox: str = '') -> InboundMessage:
    """An inbox message of the Telnyx API as an InboundMessage, its bodies and files downloaded."""
    sender = record.get('from') or {}
    items = [(item, False) for item in record.get('attachments') or []]
    items += [(item, True) for item in record.get('inline_files') or []]
    too_large = [item for item, _inline in items if int(item.get('size_bytes') or 0) > MAX_ATTACHMENT_BYTES]
    files = [(item, _attachment(item, inline)) for item, inline in items if item not in too_large]
    attachments, skipped = within_limits([loaded for _item, loaded in files if loaded is not None])
    skipped += [str(item.get('filename') or 'attachment') for item in too_large]
    skipped += [str(item.get('filename') or 'attachment') for item, loaded in files if loaded is None]
    labels = {str(label).lower() for label in record.get('labels') or []}
    received_at = record.get('received_at') or record.get('created_at')
    return InboundMessage(
        from_email=str(sender.get('email') if isinstance(sender, dict) else sender),
        from_name=str(sender.get('name') or '') if isinstance(sender, dict) else '',
        to=_emails(record.get('to')),
        cc=_emails(record.get('cc')),
        reply_to=_emails(record.get('reply_to')),
        subject=str(record.get('subject') or '')[:255],
        text=_body(record, 'text'),
        html=_body(record, 'html'),
        message_id=str(record.get('message_id') or record.get('message_id_header') or ''),
        in_reply_to=str(record.get('in_reply_to') or ''),
        references=[str(item) for item in record.get('references') or []],
        provider_id=str(record['id']),
        provider_thread_id=str(record.get('thread_id') or ''),
        received_at=parse_datetime(received_at) if isinstance(received_at, str) else None,
        attachments=attachments,
        skipped_attachments=skipped,
        is_spam=bool(labels & SPAM_LABELS),
        reply_text=str(record.get('reply_text') or '') if record.get('has_quoted_text') else '',
        is_automatic=is_automatic(record.get('headers')),
        provider_inbox_id=str(record.get('inbox_id') or inbox),
    )


def fetch_new(mailbox):
    """The inboxes' messages received since the last sync (with an overlap: the caller skips known ones). An inbox
    that can't be read doesn't stop the others."""
    params = {'page[size]': 50}
    if mailbox.last_synced_at:
        since = mailbox.last_synced_at.timestamp() - SYNC_OVERLAP_SECONDS
        params['filter[received_after]'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(since))
    failed = None
    for inbox in inboxes(mailbox):
        try:
            for record in _pages(f'/email_inboxes/{inbox}/messages', params, 'page[after]'):
                if record.get('direction', 'inbound') != 'inbound' or not record.get('id'):
                    continue
                yield Candidate(provider_id=str(record['id']),
                                load=lambda record=record, inbox=inbox: message_from_record(record, inbox))
        except ConnectorError as error:
            logger.warning('Inbox %s of %s not read: %s', inbox, mailbox.email, error)
            failed = error
    if failed:  # raised once the others are read: the next sync looks again from the same time
        raise failed


def mailbox_for_event(payload: dict, mailboxes) -> object | None:
    """The mailbox an email.received event is for: by its inbox, a recipient's address, else its domain."""
    inbox = str(payload.get('inbox_id') or '')
    recipients = {address.lower() for key in ('to', 'cc') for address in _emails(payload.get(key))}
    for mailbox in mailboxes:
        if inbox and mailbox.telnyx_inbox_id == inbox:
            return mailbox
    for mailbox in mailboxes:
        if mailbox.email.lower() in recipients:
            return mailbox
    domains = {address.rpartition('@')[2] for address in recipients}
    return next((mailbox for mailbox in mailboxes if mailbox.domain in domains), None)
