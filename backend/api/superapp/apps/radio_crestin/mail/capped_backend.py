"""At most EMAIL_DAILY_LIMIT emails a day (200: the user's rule of 2026-12-11), every email the backend sends
counted, and a part kept for sign-in, so that what anyone can set off (a review brings its station's owner an email)
can't use up the day's sign-in emails.

- Account mail (allauth's: sign-in codes, password reset, email confirmation, invitations; marked by the account
  adapter with `as_account`) may go while the day's count stays within EMAIL_DAILY_LIMIT (200).
- Every other email is a notification (owners' and reviewers' emails, terms, update emails, the team's notices):
  it goes only while the day's count stays within EMAIL_DAILY_NOTIFICATION_LIMIT (150). So 50 are always left for
  account mail.
- One count for both, per Romanian day, each recipient one email (as the provider counts them); an email that
  doesn't go isn't counted. What doesn't go is dropped and logged.
- The team (CONTACT_NOTIFY_EMAILS) gets one alert when notifications first stop that day and one when account mail
  does; the alerts always go (two a day at most) and count as sent.

The count lives in the default cache (Redis in production): without it the email goes out (failing open: a lost
count must not stop sign-in emails)."""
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
ACCOUNT = 'account'
NOTIFICATION = 'notification'


def as_account(message):
    """Marks an email as account mail (it may use the part kept for sign-in)."""
    message.mail_kind = ACCOUNT
    return message


def kind(message) -> str:
    return getattr(message, 'mail_kind', NOTIFICATION)


def today() -> str:
    return f'{timezone.now().astimezone(ROMANIA):%Y-%m-%d}'


def count_key(day: str) -> str:
    return f'email-daily-count:{day}'


def ceiling(mail_kind: str) -> int:
    total = int(getattr(settings, 'EMAIL_DAILY_LIMIT', 200))
    if mail_kind == ACCOUNT:
        return total
    return min(total, int(getattr(settings, 'EMAIL_DAILY_NOTIFICATION_LIMIT', 150)))


def recipients(message) -> int:
    return max(1, len(message.recipients()))


def take(count: int, mail_kind: str, day: str) -> bool:
    """Counts `count` more emails today if they fit under this kind's ceiling; False (and nothing counted) if not."""
    key = count_key(day)
    try:
        cache.add(key, 0, timeout=TWO_DAYS)
        if cache.incr(key, count) <= ceiling(mail_kind):
            return True
        cache.decr(key, count)
        return False
    except Exception as error:  # no cache: send rather than lose sign-in emails
        logger.error('Daily email count unavailable (%s): sending', error)
        return True


def count(amount: int, day: str):
    try:
        cache.add(count_key(day), 0, timeout=TWO_DAYS)
        cache.incr(count_key(day), amount)
    except Exception as error:
        logger.error('Daily email count unavailable (%s)', error)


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
            (allowed if take(recipients(message), kind(message), day) else dropped).append(message)
        for message in dropped:
            logger.warning('Daily email limit (%s, %s mail) reached: not sent: %r to %s recipient(s)',
                           ceiling(kind(message)), kind(message), message.subject, recipients(message))
        sent = self.inner.send_messages(allowed) if allowed else 0
        for mail_kind in dict.fromkeys(kind(message) for message in dropped):
            self.alert(day, mail_kind, next(message for message in dropped if kind(message) == mail_kind))
        return sent or 0

    def alert(self, day: str, mail_kind: str, first_dropped):
        """One email to the team the first time a kind of email stops that day."""
        from superapp.apps.radio_crestin.services import contact_notify

        team = contact_notify.recipients()
        if not team or not cache.add(f'email-daily-alert:{day}:{mail_kind}', 1, timeout=TWO_DAYS):
            return
        limit = ceiling(mail_kind)
        if mail_kind == ACCOUNT:
            what = (f'Am atins limita zilnică de {limit} de e-mailuri ({day}, ora României). Până la miezul nopții nu '
                    'mai trimitem niciun e-mail, nici de autentificare sau de parolă.')
        else:
            what = (f'Notificările au atins limita lor zilnică de {limit} de e-mailuri ({day}, ora României). Până la '
                    'miezul nopții nu mai trimitem notificări (parteneri, recenzii, termeni, actualizări); e-mailurile '
                    f'de autentificare și de parolă mai pleacă, până la {ceiling(ACCOUNT)} pe zi în total.')
        body = (f'{what}\n\nPrimul e-mail oprit: „{first_dropped.subject}”.\n\nLimitele se schimbă cu '
                'EMAIL_DAILY_LIMIT și EMAIL_DAILY_NOTIFICATION_LIMIT. Cele oprite apar în jurnalul serverului '
                '(capped_backend).')
        subject = (f'[Radio Crestin] Limita zilnică de e-mailuri atinsă ({limit})' if mail_kind == ACCOUNT else
                   f'[Radio Crestin] Limita zilnică a notificărilor atinsă ({limit})')
        message = EmailMessage(subject=subject, body=body, to=team)
        count(recipients(message), day)
        try:
            self.inner.send_messages([message])
        except Exception as error:
            logger.error('Daily email limit alert failed: %s', error)
