"""At most EMAIL_DAILY_LIMIT emails a day, every email counted (each recipient once); past it the rest are dropped
and the team gets one alert; the next day (Romania's) counts again; the settings wrap whatever backend was set."""
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.core import mail
from django.core.cache import cache
from django.core.mail import EmailMessage, get_connection, send_mail
from django.test import SimpleTestCase, override_settings

from ..mail import CAPPED_BACKEND, cap_daily_mail
from ..mail import capped_backend

LOCMEM_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'mail-cap'}}
CAPPED = dict(EMAIL_BACKEND=CAPPED_BACKEND, CAPPED_EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
              EMAIL_DAILY_LIMIT=3, CACHES=LOCMEM_CACHE)
TEAM = 'echipa@exemplu.test'
ROMANIA = ZoneInfo('Europe/Bucharest')


@override_settings(**CAPPED)
@patch.dict('os.environ', {'CONTACT_NOTIFY_EMAILS': TEAM})
class DailyLimitTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        mail.outbox = []

    def send(self, subject, to=('ascultator@exemplu.test',)):
        return send_mail(subject, 'Text', None, list(to))

    def test_the_limit_stops_the_rest_of_the_day_and_alerts_the_team_once(self):
        self.assertEqual([self.send(f'E-mail {index}') for index in range(3)], [1, 1, 1])
        self.assertEqual(self.send('Al patrulea'), 0)
        self.assertEqual(self.send('Al cincilea'), 0)
        subjects = [message.subject for message in mail.outbox]
        self.assertEqual(subjects[:3], ['E-mail 0', 'E-mail 1', 'E-mail 2'])
        alerts = [message for message in mail.outbox if 'Limita zilnică' in message.subject]
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].to, [TEAM])
        self.assertIn('Al patrulea', alerts[0].body)
        self.assertEqual(len(mail.outbox), 4)

    def test_each_recipient_counts_and_past_the_limit_nothing_goes(self):
        self.assertEqual(self.send('Doi', to=('a@exemplu.test', 'b@exemplu.test')), 1)
        self.assertEqual(self.send('Încă doi', to=('c@exemplu.test', 'd@exemplu.test')), 0)
        self.assertEqual(self.send('Unul'), 0)

    def test_a_batch_sends_what_fits(self):
        connection = get_connection()
        messages = [EmailMessage(f'Lot {index}', 'Text', None, ['a@exemplu.test']) for index in range(5)]
        self.assertEqual(connection.send_messages(messages), 3)
        self.assertEqual([m.subject for m in mail.outbox if m.subject.startswith('Lot')], ['Lot 0', 'Lot 1', 'Lot 2'])

    def test_a_new_day_in_romania_counts_again(self):
        late = datetime(2026, 12, 11, 23, 59, tzinfo=ROMANIA)
        with patch('django.utils.timezone.now', return_value=late):
            for index in range(4):
                self.send(f'Seara {index}')
        with patch('django.utils.timezone.now', return_value=datetime(2026, 12, 12, 0, 1, tzinfo=ROMANIA)):
            self.assertEqual(self.send('Dimineața'), 1)

    def test_without_the_count_the_email_still_goes(self):
        with patch.object(capped_backend.cache, 'incr', side_effect=ConnectionError('no redis')):
            self.assertEqual(self.send('Autentificare'), 1)


class SettingsTests(SimpleTestCase):
    def test_the_configured_backend_is_wrapped_once(self):
        found = {'EMAIL_BACKEND': 'django.core.mail.backends.smtp.EmailBackend'}
        cap_daily_mail(found)
        cap_daily_mail(found)
        self.assertEqual(found['EMAIL_BACKEND'], CAPPED_BACKEND)
        self.assertEqual(found['CAPPED_EMAIL_BACKEND'], 'django.core.mail.backends.smtp.EmailBackend')
        self.assertEqual(found['EMAIL_DAILY_LIMIT'], 200)
