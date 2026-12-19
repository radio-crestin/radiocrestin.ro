"""Receives the unread messages of the mailbox's IMAP INBOX (fetching them marks them read there)."""
import imaplib
import re
import ssl

from ..models import Connection
from ..services import mime
from .base import Candidate, ConnectorError

TIMEOUT = 30


def _connect(mailbox) -> imaplib.IMAP4:
    if not (mailbox.imap_server and mailbox.imap_username):
        raise ConnectorError(f'{mailbox.email} has no IMAP server')
    verified = ssl.create_default_context()  # imaplib alone doesn't check the server's certificate
    if mailbox.imap_connection_type == Connection.SSL:
        client = imaplib.IMAP4_SSL(mailbox.imap_server, mailbox.imap_port, ssl_context=verified, timeout=TIMEOUT)
    else:
        client = imaplib.IMAP4(mailbox.imap_server, mailbox.imap_port, timeout=TIMEOUT)
        if mailbox.imap_connection_type == Connection.TLS:
            client.starttls(ssl_context=verified)
    client.login(mailbox.imap_username, mailbox.imap_password)
    return client


def _uid_validity(client) -> str:
    _name, values = client.response('UIDVALIDITY')
    return (values[0] or b'').decode() if values and values[0] else '0'


def fetch_new(mailbox):
    """Unread messages, each known by the server's UIDVALIDITY and UID (never by a header the sender chose)."""
    client = _connect(mailbox)
    try:
        client.select('INBOX')
        validity = _uid_validity(client)
        status, data = client.uid('search', None, 'UNSEEN')
        if status != 'OK':
            raise ConnectorError(f'IMAP search failed: {status}')
        for uid in data[0].split():
            if not re.fullmatch(rb'\d+', uid):
                continue
            status, parts = client.uid('fetch', uid, '(RFC822)')
            if status != 'OK' or not parts or not isinstance(parts[0], tuple):
                continue
            raw = parts[0][1]
            if len(raw) > mime.MAX_RAW_BYTES:
                continue
            provider_id = f'imap:{validity}:{uid.decode()}'
            yield Candidate(provider_id=provider_id, load=lambda raw=raw, pid=provider_id: _loaded(raw, pid))
    finally:
        try:
            client.logout()
        except (imaplib.IMAP4.error, OSError):
            pass


def _loaded(raw: bytes, provider_id: str):
    message = mime.parse(raw)
    message.provider_id = provider_id
    return message
