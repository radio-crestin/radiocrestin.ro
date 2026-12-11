"""At most EMAIL_DAILY_LIMIT emails a day (200: the user's rule of 2026-12-11), every email the backend sends
counted: sign-in and password emails, the partners' and the reviews' emails, the team's notices. The day is
Romania's. Each recipient counts as one email, as the provider counts them. Past the limit the rest of the day's
emails are dropped and logged, and the team (CONTACT_NOTIFY_EMAILS) gets one alert, sent past the limit.

The count lives in the default cache (Redis in production): without it the email goes out (failing open: a
lost count must not stop sign-in emails)."""
import logging
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.cache import cache
from django.core.mail import EmailMessage, get_connection
from django.core.mail.backends.base import BaseEmailBackend
from django.utils import timezone

logger = logging.getLogger(__name__)

ROMANIA = ZoneInfo('Europe/Bucharest')
TWO_DAYS = 2 * 24 * 3600


def today() -> str:
    return f'{timezone.now().astimezone(ROMANIA):%Y-%m-%d}'


def count_key(day: str) -> str:
    return f'email-daily-count:{day}'


def limit() -> int:
    return int(getattr(settings, 'EMAIL_DAILY_LIMIT', 200))


def recipients(message) -> int:
    return max(1, len(message.recipients()))


def take(count: int, day: str) -> bool:
    """Counts `count` more emails today; False once they would pass the limit."""
    try:
        key = count_key(day)
        cache.add(key, 0, timeout=TWO_DAYS)
        return cache.incr(key, count) <= limit()
    except Exception as error:  # no cache: send rather than lose sign-in emails
        logger.error('Daily email count unavailable (%s): sending', error)
        return True


class CappedEmailBackend(BaseEmailBackend):
    """Wraps CAPPED_EMAIL_BACKEND (the real one)."""

    def __init__(self, fail_silently=False, **kwargs):
        super().__init__(fail_silently=fail_silently)
        self.inner = get_connection(settings.CAPPED_EMAIL_BACKEND, fail_silently=fail_silently, **kwargs)

    def open(self):
        return self.inner.open()

    def close(self):
        return self.inner.close()

    def send_messages(self, email_messages):
        day = today()
        allowed, dropped = [], []
        for message in email_messages:
            (allowed if take(recipients(message), day) else dropped).append(message)
        for message in dropped:
            logger.warning('Daily email limit (%s) reached: not sent: %r to %s recipient(s)', limit(),
                           message.subject, recipients(message))
        sent = self.inner.send_messages(allowed) if allowed else 0
        if dropped:
            self.alert(day, dropped[0])
        return sent or 0

    def alert(self, day: str, first_dropped):
        """One email to the team the first time the limit stops one that day (past the limit itself)."""
        from superapp.apps.radio_crestin.services import contact_notify

        team = contact_notify.recipients()
        if not team or not cache.add(f'email-daily-alert:{day}', 1, timeout=TWO_DAYS):
            return
        body = (
            f'Am atins limita zilnică de {limit()} de e-mailuri ({day}, ora României). Până la miezul nopții nu mai '
            'trimitem niciun e-mail: autentificare, parole, parteneri, recenzii, notificări.\n\n'
            f'Primul e-mail oprit: „{first_dropped.subject}”.\n\n'
            'Limita se schimbă cu EMAIL_DAILY_LIMIT. Cele oprite apar în jurnalul serverului (capped_backend).'
        )
        message = EmailMessage(subject=f'[Radio Crestin] Limita zilnică de e-mailuri atinsă ({limit()})',
                               body=body, to=team)
        try:
            self.inner.send_messages([message])
        except Exception as error:
            logger.error('Daily email limit alert failed: %s', error)
