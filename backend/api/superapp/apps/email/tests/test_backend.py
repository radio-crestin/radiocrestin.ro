from unittest import mock

from django.core import mail
from django.core.mail import EmailMultiAlternatives, get_connection
from django.test import TestCase, override_settings

from superapp.apps.email.backend import NoMailboxCanSend
from superapp.apps.email.models import Direction, Email, Mailbox, Status
from superapp.apps.email.services import outbox
from superapp.apps.email.tests.helpers import STORAGE_PATH, FakeResponse, mailbox, telnyx_api

BACKEND = 'superapp.apps.email.backend.EmailBackend'


@override_settings(EMAIL_BACKEND=BACKEND, TELNYX_API_KEY='key', SUPERAPP_EMAIL_STORAGE=STORAGE_PATH)
class PlatformEmailTests(TestCase):
    def setUp(self):
        self.mailbox = mailbox()
        patches, self.calls = telnyx_api({
            'POST /email_messages': FakeResponse(202, {'data': {'id': 'msg-1', 'status': 'queued'}}),
        })
        patches.start()
        self.addCleanup(patches.stop)

    def _sent_body(self):
        return next(kwargs['json'] for key, kwargs in self.calls if key == 'POST /email_messages')

    def test_send_mail_is_stored_and_sent_through_telnyx(self):
        message = EmailMultiAlternatives(
            'Hello', 'Plain text', 'Radio <contact@mail.example.org>', ['Ana <ana@example.com>'],
            reply_to=['team@example.org'],
        )
        message.attach_alternative('<p><b>Rich</b></p>', 'text/html')
        message.attach('note.txt', 'a note', 'text/plain')
        self.assertEqual(message.send(), 1)

        email_obj = Email.objects.get()
        self.assertEqual((email_obj.direction, email_obj.status, email_obj.provider_id),
                         (Direction.OUTGOING, Status.SENT, 'msg-1'))
        self.assertEqual(email_obj.to_emails, ['ana@example.com'])
        self.assertEqual(email_obj.thread.mailbox, self.mailbox)
        body = self._sent_body()
        self.assertEqual(body['from'], {'email': 'contact@mail.example.org', 'name': 'Radio'})
        self.assertEqual(body['to'], [{'email': 'ana@example.com'}])
        self.assertEqual(body['reply_to'], 'team@example.org')
        self.assertEqual(body['html_body'], '<p><b>Rich</b></p>')
        self.assertEqual(body['attachments'][0]['filename'], 'note.txt')
        idempotency = next(kwargs['headers']['Idempotency-Key'] for key, kwargs in self.calls)
        self.assertEqual(idempotency, str(email_obj.id))

    def test_any_sender_goes_out_from_the_default_mailbox(self):
        mail.send_mail('Hi', 'Body', 'noreply@elsewhere.example', ['ana@example.com'])
        self.assertEqual(self._sent_body()['from']['email'], 'contact@mail.example.org')

    def test_private_emails_are_not_kept(self):
        message = EmailMultiAlternatives('Your code', 'Code: 123456', None, ['ana@example.com'],
                                         headers={'X-Email-Private': '1'})
        message.send()
        email_obj = Email.objects.get()
        self.assertTrue(email_obj.is_private)
        self.assertEqual((email_obj.body_text, email_obj.body_html), ('', ''))
        self.assertEqual(self._sent_body()['text_body'], 'Code: 123456')
        self.assertNotIn('X-Email-Private', self._sent_body().get('headers', {}))

    def test_a_telnyx_outage_is_tried_once_more(self):
        responses = iter([FakeResponse(503, {'errors': []}), FakeResponse(202, {'data': {'id': 'msg-2'}})])
        with mock.patch('superapp.apps.email.connectors.telnyx.requests.request', side_effect=lambda *a, **k: next(responses)), \
                mock.patch('superapp.apps.email.connectors.telnyx.time.sleep'):
            mail.send_mail('Hi', 'Body', None, ['ana@example.com'])
        self.assertEqual(Email.objects.get().provider_id, 'msg-2')

    def test_a_failed_send_is_kept_with_its_error(self):
        self.calls.clear()
        patches, _calls = telnyx_api({'POST /email_messages': FakeResponse(422, {'errors': [{'code': '10007'}]})})
        patches.start()
        self.addCleanup(patches.stop)
        with self.assertRaises(Exception):
            mail.send_mail('Hi', 'Body', None, ['ana@example.com'])
        email_obj = Email.objects.get()
        self.assertEqual(email_obj.status, Status.FAILED)
        self.assertIn('10007', email_obj.error_message)


    def test_a_private_email_that_fails_keeps_nothing_and_is_not_resent(self):
        patches, _calls = telnyx_api({'POST /email_messages': FakeResponse(500, {'errors': []})})
        patches.start()
        self.addCleanup(patches.stop)
        message = EmailMultiAlternatives('Your code', 'Code: 123456', None, ['ana@example.com'],
                                         headers={'X-Email-Private': '1'})
        with self.assertRaises(Exception):
            message.send()
        email_obj = Email.objects.get()
        self.assertEqual((email_obj.status, email_obj.body_text), (Status.FAILED, ''))
        with self.assertRaises(ValueError):
            outbox.deliver(email_obj)


@override_settings(EMAIL_BACKEND=BACKEND, DEBUG=True,
                   SUPERAPP_EMAIL_FALLBACK_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class FallbackTests(TestCase):
    def send(self, **kwargs):
        message = EmailMultiAlternatives('Hi', 'Body', None, ['ana@example.com'], **kwargs)
        return get_connection().send_messages([message])

    def test_without_a_mailbox_mail_goes_to_the_fallback(self):
        Mailbox.objects.all().delete()
        self.assertEqual(self.send(), 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertFalse(Email.objects.exists())

    @override_settings(TELNYX_API_KEY='')
    def test_a_telnyx_mailbox_without_a_key_uses_the_fallback(self):
        mailbox()
        self.assertEqual(self.send(), 1)
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(DEBUG=False, TELNYX_API_KEY='')
    def test_in_production_a_mailbox_that_cannot_send_raises_and_logs_nothing(self):
        mailbox()
        with self.assertRaises(NoMailboxCanSend):
            self.send(headers={'X-Email-Private': '1'})
        self.assertEqual(mail.outbox, [])

    def test_the_fallback_never_gets_the_internal_headers(self):
        Mailbox.objects.all().delete()
        self.send(headers={'X-Email-Private': '1', 'X-Email-Thread': 'x'})
        self.assertNotIn('X-Email-Private', mail.outbox[0].extra_headers)
        self.assertNotIn('X-Email-Thread', mail.outbox[0].extra_headers)
