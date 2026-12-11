"""At most EMAIL_DAILY_LIMIT emails a day, every email counted (each recipient once), and a part kept for account
mail: notifications stop at EMAIL_DAILY_NOTIFICATION_LIMIT, account mail (allauth's, marked by the adapter) goes on to
the total; the team gets one alert per kind; the next day (Romania's) counts again; password resets are limited per
address; the settings wrap whatever backend was set."""
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.mail import EmailMessage, get_connection, send_mail
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from ..mail import CAPPED_BACKEND, cap_daily_mail
from ..mail import capped_backend
from ..mail.capped_backend import ACCOUNT, as_account

LOCMEM_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'mail-cap'}}
CAPPED = dict(EMAIL_BACKEND=CAPPED_BACKEND, CAPPED_EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
              EMAIL_DAILY_LIMIT=5, EMAIL_DAILY_NOTIFICATION_LIMIT=3, CACHES=LOCMEM_CACHE)
TEAM = 'echipa@exemplu.test'
ROMANIA = ZoneInfo('Europe/Bucharest')


def notify(subject, to=('ascultator@exemplu.test',)):
    return send_mail(subject, 'Text', None, list(to))


def account_mail(subject, to='cont@exemplu.test'):
    return get_connection().send_messages([as_account(EmailMessage(subject, 'Cod', None, [to]))])


def subjects():
    return [message.subject for message in mail.outbox]


@override_settings(**CAPPED)
@patch.dict('os.environ', {'CONTACT_NOTIFY_EMAILS': TEAM})
class DailyLimitTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        mail.outbox = []

    def test_notifications_stop_first_and_leave_the_rest_to_account_mail(self):
        self.assertEqual([notify(f'Notificare {index}') for index in range(4)], [1, 1, 1, 0])
        alerts = [message for message in mail.outbox if 'Limita zilnică a notificărilor' in message.subject]
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].to, [TEAM])
        self.assertIn('Notificare 3', alerts[0].body)
        # The alert counted (4 of 5): one account email still goes, then nothing.
        self.assertEqual(account_mail('Cod de autentificare'), 1)
        self.assertEqual(account_mail('Alt cod'), 0)
        self.assertEqual(notify('Încă o notificare'), 0)
        self.assertEqual(len([s for s in subjects() if 'Limita zilnică de e-mailuri' in s]), 1)
        self.assertEqual(subjects().count('Cod de autentificare'), 1)
        self.assertNotIn('Alt cod', subjects())

    def test_a_dropped_notification_takes_nothing_from_account_mail(self):
        for index in range(10):
            notify(f'Notificare {index}')
        self.assertEqual([account_mail(f'Cod {index}') for index in range(2)], [1, 0])  # 3 + alert + 1 = 5

    def test_account_mail_first_leaves_notifications_less(self):
        self.assertEqual([account_mail(f'Cod {index}') for index in range(3)], [1, 1, 1])
        self.assertEqual([notify('Notificare'), account_mail('Cod 3')], [0, 1])

    def test_each_recipient_counts(self):
        self.assertEqual(notify('Doi', to=('a@exemplu.test', 'b@exemplu.test')), 1)
        self.assertEqual(notify('Unul'), 1)
        self.assertEqual(notify('Încă doi', to=('c@exemplu.test', 'd@exemplu.test')), 0)

    def test_a_batch_sends_what_fits(self):
        messages = [EmailMessage(f'Lot {index}', 'Text', None, ['a@exemplu.test']) for index in range(5)]
        self.assertEqual(get_connection().send_messages(messages), 3)
        self.assertEqual([s for s in subjects() if s.startswith('Lot')], ['Lot 0', 'Lot 1', 'Lot 2'])

    def test_a_new_day_in_romania_counts_again(self):
        with patch('django.utils.timezone.now', return_value=datetime(2026, 12, 11, 23, 59, tzinfo=ROMANIA)):
            for index in range(4):
                notify(f'Seara {index}')
        with patch('django.utils.timezone.now', return_value=datetime(2026, 12, 12, 0, 1, tzinfo=ROMANIA)):
            self.assertEqual(notify('Dimineața'), 1)

    def test_without_the_count_the_email_still_goes(self):
        with patch.object(capped_backend.cache, 'incr', side_effect=ConnectionError('no redis')):
            self.assertEqual(account_mail('Autentificare'), 1)


@override_settings(**CAPPED, ACCOUNT_RATE_LIMITS={'reset_password': '10/h/ip,3/h/key'})
class AccountMailTests(TestCase):
    def setUp(self):
        cache.clear()
        mail.outbox = []

    def test_password_reset_is_account_mail_and_limited_per_address(self):
        user = get_user_model().objects.create_user(email='cont@exemplu.test', password='parola-veche-1')
        user.is_staff = True
        user.save()
        with patch.object(capped_backend, 'take', wraps=capped_backend.take) as take:
            for _ in range(4):
                self.client.post(reverse('account_reset_password'), {'email': 'cont@exemplu.test'})
        self.assertEqual(len(mail.outbox), 3)
        self.assertEqual({call.args[1] for call in take.call_args_list}, {ACCOUNT})

    def test_the_project_limits_password_resets(self):
        from django.conf import settings

        self.assertEqual(settings.ACCOUNT_RATE_LIMITS['reset_password'], '10/h/ip,3/h/key')


class SettingsTests(SimpleTestCase):
    def test_the_configured_backend_is_wrapped_once(self):
        found = {'EMAIL_BACKEND': 'django.core.mail.backends.smtp.EmailBackend'}
        cap_daily_mail(found)
        cap_daily_mail(found)
        self.assertEqual(found['EMAIL_BACKEND'], CAPPED_BACKEND)
        self.assertEqual(found['CAPPED_EMAIL_BACKEND'], 'django.core.mail.backends.smtp.EmailBackend')
        self.assertEqual((found['EMAIL_DAILY_LIMIT'], found['EMAIL_DAILY_NOTIFICATION_LIMIT']), (200, 150))
