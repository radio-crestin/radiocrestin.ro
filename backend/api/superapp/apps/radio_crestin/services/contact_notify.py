"""Emails the team about a new contact message: plain text, Reply-To the sender.

Sent only when CONTACT_NOTIFY_EMAILS (comma separated) is set, from the email app's default mailbox.
The admin's address is CONTACT_ADMIN_BASE_URL.
"""
import os

from django.core.mail import EmailMessage
from django.urls import reverse
from django.utils.translation import gettext as _

from ..models import ContactMessage

RECIPIENTS_ENV = 'CONTACT_NOTIFY_EMAILS'
ADMIN_BASE_URL_ENV = 'CONTACT_ADMIN_BASE_URL'
DEFAULT_ADMIN_BASE_URL = 'https://api.radiocrestin.ro'


def recipients() -> list[str]:
    return [address.strip() for address in os.environ.get(RECIPIENTS_ENV, '').split(',') if address.strip()]


def admin_url(message: ContactMessage) -> str:
    base = os.environ.get(ADMIN_BASE_URL_ENV, DEFAULT_ADMIN_BASE_URL).rstrip('/')
    return base + reverse('admin:radio_crestin_contactmessage_change', args=(message.pk,))


def _one_line(text: str) -> str:
    """Header-safe: no line breaks."""
    return ' '.join(text.split())


def summary(message: ContactMessage) -> str:
    """The message as plain text: who sent it, what they wrote and answered, the admin's link."""
    source = f'{message.source or "web"} {message.platform} {message.app_version}'.rstrip()
    lines = [
        _('%(kind)s from %(name)s <%(email)s>') % {
            'kind': message.get_kind_display(), 'name': message.name or '-', 'email': message.email},
        _('Phone: %(phone)s') % {'phone': message.phone or '-'},
        _('Source: %(source)s') % {'source': source},
        '',
    ]
    if message.message:
        lines += [message.message, '']
    lines += [f'{name}: {value}' for name, value in message.details.items()]
    image_count = message.images.count()
    if image_count:
        lines += ['', _('Images: %(count)d') % {'count': image_count}]
    lines += ['', _('Open in the admin: %(url)s') % {'url': admin_url(message)}]
    return '\n'.join(lines)


def build_email(message: ContactMessage) -> EmailMessage:
    subject = _one_line(f'[Radio Creștin] {message.get_kind_display()}: {message.subject or message.email}')[:180]
    return EmailMessage(subject=subject, body=summary(message), to=recipients(), reply_to=[message.email])


def send(message: ContactMessage) -> bool:
    if not recipients():
        return False
    build_email(message).send(fail_silently=False)
    return True
