"""Mail through the relay set in Settings > Mail.

``EMAIL_BACKEND = "superapp.apps.admin_portal.settings_groups.mail.EmailBackend"`` (admin-portal sets it unless the
project or an app sets its own). While Mail is on, every message goes through the relay set there; while it is off,
through ``SUPERAPP_SETTINGS_MAIL_FALLBACK_BACKEND``: setup.py makes it Django's console backend when the project names
no server (``EMAIL_HOST``), so mail without a provider is printed to the log, never sent; with ``EMAIL_HOST`` it is
Django's SMTP backend with the ``EMAIL_*`` settings, as before.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.conf import settings
from django.core.mail import get_connection
from django.core.mail.backends.base import BaseEmailBackend
from django.core.mail.backends.smtp import EmailBackend as SMTPBackend

if TYPE_CHECKING:
    from collections.abc import Sequence

    from django.core.mail import EmailMessage

DEFAULT_FALLBACK = "django.core.mail.backends.smtp.EmailBackend"
TIMEOUT = 10  # seconds: a relay that doesn't answer must not hold a request for minutes


def relay_connection(config: Any, *, fail_silently: bool = False, **kwargs: Any) -> SMTPBackend:
    """An SMTP connection to the relay of ``config`` (a ``MailSettings``)."""
    return SMTPBackend(
        host=config.host,
        port=config.port,
        username=config.username or None,
        password=config.password or None,
        use_tls=config.security == "starttls",
        use_ssl=config.security == "tls",
        timeout=TIMEOUT,
        fail_silently=fail_silently,
        **kwargs,
    )


def fallback_backend() -> str:
    """The backend mail goes through while Mail is off (never this one: that would call itself)."""
    found = getattr(settings, "SUPERAPP_SETTINGS_MAIL_FALLBACK_BACKEND", None) or DEFAULT_FALLBACK
    return DEFAULT_FALLBACK if found == f"{__name__}.EmailBackend" else found


class EmailBackend(BaseEmailBackend):
    """Sends through the relay of Settings > Mail while it is on, else through the fallback backend."""

    def __init__(self, fail_silently: bool = False, **kwargs: Any) -> None:
        from .models import MailSettings  # noqa: PLC0415

        super().__init__(fail_silently=fail_silently)
        config = MailSettings.load()
        self.from_address = config.from_address if config.enabled else ""
        if config.enabled:
            self.inner = relay_connection(config, fail_silently=fail_silently, **kwargs)
        else:
            self.inner = get_connection(fallback_backend(), fail_silently=fail_silently, **kwargs)

    def open(self) -> Any:
        return self.inner.open()

    def close(self) -> None:
        self.inner.close()

    def send_messages(self, email_messages: Sequence[EmailMessage]) -> int:
        if self.from_address:
            for message in email_messages:
                message.from_email = self.from_address
        return self.inner.send_messages(email_messages)
