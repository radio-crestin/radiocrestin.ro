"""At most EMAIL_DAILY_LIMIT emails a day (200: the user's rule of 2026-12-11), every email the backend sends
counted: sign-in and password emails, the partners' and the reviews' emails, the team's notices. The day is
Romania's. Each recipient counts as one email, as the provider counts them. Past the limit the rest of the day's
emails are dropped and logged, and the team (CONTACT_NOTIFY_EMAILS) gets one alert, sent past the limit.

Within the 200, notification mail (partners, reviews, terms, the team's notices: anything that anonymous traffic can
set off) stops at EMAIL_DAILY_NOTIFICATION_LIMIT (150), so account mail (sign-in, password reset, email
confirmation, security notices: allauth's, marked ACCOUNT_HEADER by the account adapter) keeps the rest: review or
contact-form spam can't use up the day and lock people out.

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


ACCOUNT_HEADER = 'X-Radio-Crestin-Mail'  # "account" on allauth's emails (partners/adapters.py)


def count_key(day: str, kind: str = '') -> str:
    return f'email-daily-count:{kind + ":" if kind else ""}{day}'


def limit() -> int:
    return int(getattr(settings, 'EMAIL_DAILY_LIMIT', 200))


def notification_limit() -> int:
    return min(limit(), int(getattr(settings, 'EMAIL_DAILY_NOTIFICATION_LIMIT', 150)))


def is_account_mail(message) -> bool:
    return (getattr(message, 'extra_headers', None) or {}).get(ACCOUNT_HEADER) == 'account'


def recipients(message) -> int:
    return max(1, len(message.recipients()))


def _counted(key: str, count: int) -> int:
    cache.add(key, 0, timeout=TWO_DAYS)
    return cache.incr(key, count)


def take(count: int, day: str, account: bool = True) -> bool:
    """Counts `count` more emails today; False once they would pass the limit (notification mail: its own, lower)."""
    try:
        if not account and _counted(count_key(day, 'notification'), count) > notification_limit():
            return False
        return _counted(count_key(day), count) <= limit()
    except Exception as error:  # no cache: send rather than lose sign-in emails
        logger.error('Daily email count unavailable (%s): sending', error)
        return True


def has_room(count: int = 1) -> bool:
    """Whether `count` more account emails may leave today, without counting them: a form says so before it
    tries (an invitation), instead of an email dropped after the page said it was sent."""
    try:
        return (cache.get(count_key(today())) or 0) + count <= limit()
    except Exception:  # no cache: the email goes out (take() fails open too)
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
            (allowed if take(recipients(message), day, account=is_account_mail(message)) else dropped).append(message)
        for message in dropped:
            logger.warning('Daily email limit (%s) reached: not sent: %r to %s recipient(s)', limit(),
                           message.subject, recipients(message))
        sent = self.inner.send_messages(allowed) if allowed else 0
        if dropped:
            self.alert(day, dropped[0])
        return sent or 0

    def alert(self, day: str, first_dropped):
        """One email to the team the first time a limit stops one that day (past the limit itself): once for the
        notifications' limit, once for the whole day's."""
        from superapp.apps.radio_crestin.services import contact_notify

        account = is_account_mail(first_dropped)
        kind, number = ('all', limit()) if account else ('notification', notification_limit())
        team = contact_notify.recipients()
        if not team or not cache.add(f'email-daily-alert:{kind}:{day}', 1, timeout=TWO_DAYS):
            return
        if account:
            stopped = 'niciun e-mail: autentificare, parole, parteneri, recenzii, notificări'
        else:
            stopped = ('notificări (parteneri, recenzii, termeni, mesaje). Trimitem în continuare e-mailuri '
                       f'pentru autentificare și parole, în limita a {limit()} pe zi')
        body = (
            f'Am atins limita zilnică de e-mailuri ({number}) ({day}, ora României). Până la miezul nopții nu mai '
            f'trimitem {stopped}.\n\n'
            f'Primul e-mail oprit: „{first_dropped.subject}”.\n\n'
            'Puteți modifica limitele prin EMAIL_DAILY_LIMIT și EMAIL_DAILY_NOTIFICATION_LIMIT. E-mailurile oprite apar în jurnalul '
            'serverului (capped_backend).'
        )
        message = EmailMessage(subject=f'[Radio Creștin] Limita zilnică de e-mailuri atinsă ({number})',
                               body=body, to=team)
        try:
            self.inner.send_messages([message])
        except Exception as error:
            logger.error('Daily email limit alert failed: %s', error)
