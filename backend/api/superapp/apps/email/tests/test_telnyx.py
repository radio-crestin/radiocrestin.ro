from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from superapp.apps.email.connectors import telnyx
from superapp.apps.email.models import Direction, Email, Status
from superapp.apps.email.services import forwarding, inbound, outbox
from superapp.apps.email.tests.helpers import (
    PUBLIC_KEY, STORAGE_PATH, FakeResponse, admin_user, mailbox, signed, telnyx_api,
)

TEXT_URL = 'https://us-east-1.telnyxcloudstorage.com/bodies/m1.txt'
FILE_URL = 'https://email-content.telnyxstorage.com/files/photo.png'
PNG = b'\x89PNG\r\n\x1a\n' + b'0' * 64


def inbox_record(**fields):
    return {
        'id': 'in-1', 'direction': 'inbound', 'from': {'email': 'ana@example.com', 'name': 'Ana'},
        'to': [{'email': 'contact@mail.example.org'}], 'cc': [], 'reply_to': [], 'subject': 'Question',
        'text_body_url': TEXT_URL, 'html_body_url': None, 'message_id': '<q1@example.com>', 'in_reply_to': None,
        'references': [], 'thread_id': 'thr-1', 'received_at': '2026-12-09T10:00:00Z', 'labels': [],
        'attachments': [{'filename': 'photo.png', 'content_type': 'image/png', 'url': FILE_URL, 'size_bytes': len(PNG)}],
        'inline_files': [], **fields,
    }


@override_settings(TELNYX_API_KEY='key', TELNYX_PUBLIC_KEY=PUBLIC_KEY, SUPERAPP_EMAIL_STORAGE=STORAGE_PATH)
class WebhookTests(TestCase):
    def setUp(self):
        self.mailbox = mailbox()
        self.url = reverse('email_telnyx_webhook')

    def post(self, body, headers=None):
        raw, signature = signed(body)
        return self.client.post(self.url, raw, content_type='application/json', **(headers or signature))

    def test_unsigned_or_forged_requests_are_refused(self):
        raw, headers = signed({'data': {'event_type': 'email.received'}})
        self.assertEqual(self.client.post(self.url, raw, content_type='application/json').status_code, 403)
        headers['HTTP_TELNYX_SIGNATURE_ED25519'] = headers['HTTP_TELNYX_SIGNATURE_ED25519'][::-1]
        self.assertEqual(self.client.post(self.url, raw, content_type='application/json', **headers).status_code, 403)

    def test_old_signatures_are_refused(self):
        raw, headers = signed({'data': {'event_type': 'email.received'}}, at=1_000_000)
        self.assertEqual(self.client.post(self.url, raw, content_type='application/json', **headers).status_code, 403)

    def test_a_received_mail_starts_a_sync_of_its_mailbox(self):
        with mock.patch('superapp.apps.email.tasks.sync_mailbox.delay') as delay:
            response = self.post({'data': {'event_type': 'email.received', 'payload': {'inbox_id': 'inbox-1'}}})
        self.assertEqual(response.status_code, 200)
        delay.assert_called_once_with(str(self.mailbox.pk))

    def test_delivery_events_update_the_sent_email(self):
        email_obj = outbox.create(self.mailbox, to=['ana@example.com', 'ion@example.com'], subject='Hi', text='x')
        Email.objects.filter(pk=email_obj.pk).update(status=Status.SENT, provider_id='msg-1')

        def event(kind, address):
            return {'data': {'event_type': kind, 'occurred_at': '2026-12-09T10:00:00Z',
                             'payload': {'id': 'msg-1', 'to': {'email': address}}}}

        self.post(event('email.delivered', 'ana@example.com'))
        self.assertEqual(Email.objects.get(pk=email_obj.pk).status, Status.SENT)
        self.post(event('email.delivered', 'ion@example.com'))
        self.post(event('email.sent', 'ion@example.com'))  # late and out of order: ignored
        email_obj.refresh_from_db()
        self.assertEqual(email_obj.status, Status.DELIVERED)
        self.assertEqual(email_obj.delivery['ion@example.com']['status'], 'delivered')
        self.post(event('email.bounced', 'ana@example.com'))
        self.assertEqual(Email.objects.get(pk=email_obj.pk).status, Status.BOUNCED)


@override_settings(TELNYX_API_KEY='key', SUPERAPP_EMAIL_STORAGE=STORAGE_PATH)
class SyncTests(TestCase):
    def setUp(self):
        self.mailbox = mailbox(forward_to='me@example.net')

    def sync(self, records, extra=None):
        patches, calls = telnyx_api({
            'GET /email_inboxes': FakeResponse(200, {'data': [{'id': 'inbox-1', 'address': 'contact@mail.example.org'}], 'meta': {}}),
            'GET /email_inboxes/inbox-1/messages': FakeResponse(200, {'data': records, 'meta': {}}),
            TEXT_URL: FakeResponse(content='Hello, can you help?'.encode()),
            FILE_URL: FakeResponse(content=PNG),
            **(extra or {}),
        })
        with patches, mock.patch('superapp.apps.email.tasks.forward_email.delay') as forward:
            with self.captureOnCommitCallbacks(execute=True):
                count = inbound.sync(self.mailbox)
        return count, calls, forward

    def test_new_mail_is_stored_once_with_its_files_and_forwarded(self):
        count, _calls, forward = self.sync([inbox_record()])
        self.assertEqual(count, 1)
        email_obj = Email.objects.get()
        self.assertEqual((email_obj.direction, email_obj.from_email, email_obj.body_text),
                         (Direction.INCOMING, 'ana@example.com', 'Hello, can you help?'))
        attachment = email_obj.attachments.get()
        self.assertEqual((attachment.filename, attachment.image_type), ('photo.png', 'image/png'))
        self.assertEqual(email_obj.thread.unread_count, 1)
        forward.assert_called_once_with(str(email_obj.pk))
        self.assertEqual(self.sync([inbox_record()])[0], 0)

    def test_content_from_other_hosts_is_never_fetched(self):
        record = inbox_record(text_body_url='https://169.254.169.254/latest/meta-data', attachments=[
            {'filename': 'x', 'url': 'http://email-content.telnyxstorage.com/x', 'size_bytes': 3}])
        count, calls, _forward = self.sync([record])
        self.assertFalse([key for key, _kwargs in calls if '169.254' in key or key.startswith('GET http:')])
        email_obj = Email.objects.get()
        self.assertEqual((count, email_obj.body_text, email_obj.attachments.count()), (1, '', 0))
        self.assertEqual(email_obj.metadata['skipped_attachments'], ['x'])

    def test_a_reply_joins_its_conversation(self):
        sent = outbox.create(self.mailbox, to=['ana@example.com'], subject='Question', text='Asked')
        Email.objects.filter(pk=sent.pk).update(status=Status.SENT)
        self.sync([inbox_record(subject='Re: Question', in_reply_to=sent.message_id, attachments=[])])
        self.assertEqual(Email.objects.get(direction=Direction.INCOMING).thread_id, sent.thread_id)

    def test_catch_all_inboxes_on_the_domain_are_received_and_replied_through(self):
        inboxes = [{'id': 'inbox-1', 'address': 'contact@mail.example.org'},
                   {'id': 'inbox-2', 'address': 'hello@mail.example.org'},
                   {'id': 'inbox-3', 'address': 'news@other.example'}]
        hello = inbox_record(id='in-h', to=[{'email': 'hello@mail.example.org'}], inbox_id='inbox-2', attachments=[])
        _count, calls, _forward = self.sync([], {
            'GET /email_inboxes': FakeResponse(200, {'data': inboxes, 'meta': {}}),
            'GET /email_inboxes/inbox-2/messages': FakeResponse(200, {'data': [hello], 'meta': {}}),
        })
        self.assertFalse([key for key, _kwargs in calls if 'inbox-3' in key])  # another domain
        received = Email.objects.get(provider_id='in-h')
        self.assertEqual((received.to_emails, received.metadata['provider_inbox_id']), (['hello@mail.example.org'], 'inbox-2'))

        reply = outbox.create(self.mailbox, to=['ana@example.com'], subject='Re: Question', text='Hi', parent=received, kind='reply')
        patches, calls = telnyx_api({
            'POST /email_inboxes/inbox-2/messages/in-h/drafts': FakeResponse(201, {'data': {'id': 'draft-h'}}),
            'POST /email_inboxes/inbox-2/drafts/draft-h/send': FakeResponse(200, {'data': {'id': 'out-h'}}),
        })
        with patches:
            outbox.deliver(reply)
        self.assertEqual(calls[0][1]['json']['from_email'], 'contact@mail.example.org')

    def test_a_received_event_for_a_catch_all_address_finds_the_domains_mailbox(self):
        payload = {'inbox_id': 'inbox-9', 'to': [{'email': 'info@mail.example.org'}]}
        self.assertEqual(telnyx.mailbox_for_event(payload, [self.mailbox]), self.mailbox)
        self.assertIsNone(telnyx.mailbox_for_event({'to': [{'email': 'x@other.example'}]}, [self.mailbox]))

    def test_spam_is_not_forwarded(self):
        _count, _calls, forward = self.sync([inbox_record(labels=['telnyx:spam'], attachments=[])])
        self.assertTrue(Email.objects.get().thread.is_spam)
        forward.assert_not_called()


class SignatureTests(TestCase):
    def test_signature_check(self):
        raw, headers = signed({'a': 1})
        timestamp, signature = headers['HTTP_TELNYX_TIMESTAMP'], headers['HTTP_TELNYX_SIGNATURE_ED25519']
        self.assertTrue(telnyx.signature_is_valid(raw, signature, timestamp, PUBLIC_KEY))
        self.assertFalse(telnyx.signature_is_valid(raw + b' ', signature, timestamp, PUBLIC_KEY))
        self.assertFalse(telnyx.signature_is_valid(raw, 'not base64!', timestamp, PUBLIC_KEY))
        self.assertFalse(telnyx.signature_is_valid(raw, signature, 'soon', PUBLIC_KEY))


@override_settings(TELNYX_API_KEY='key', SUPERAPP_EMAIL_STORAGE=STORAGE_PATH)
class ReplyTests(TestCase):
    def test_a_reply_to_received_mail_goes_out_as_a_telnyx_reply_draft(self):
        box = mailbox()
        received = inbound.receive(box, telnyx.InboundMessage(
            from_email='ana@example.com', subject='Question', text='Hi', provider_id='in-1', message_id='<q1@x>'))
        reply = outbox.create(box, to=['ana@example.com'], cc=['ion@example.com'], subject='Re: Question',
                              text='Answer', parent=received, kind='reply')
        patches, calls = telnyx_api({
            'POST /email_inboxes/inbox-1/messages/in-1/drafts': FakeResponse(201, {'data': {'id': 'draft-1'}}),
            'POST /email_inboxes/inbox-1/drafts/draft-1/send': FakeResponse(200, {'data': {'id': 'out-1'}}),
        })
        with patches:
            outbox.deliver(reply)
        draft_body = calls[0][1]['json']
        self.assertEqual((draft_body['to'], draft_body['cc']), ([{'email': 'ana@example.com'}], [{'email': 'ion@example.com'}]))
        self.assertNotIn('in_reply_to_message_id', draft_body)
        reply.refresh_from_db()
        self.assertEqual((reply.status, reply.provider_id, reply.thread_id), (Status.SENT, 'out-1', received.thread_id))
        self.assertEqual(reply.message_id, '<out-1@mail.example.org>')

    def test_an_answer_to_our_email_joins_its_conversation_by_the_message_id_telnyx_gave_it(self):
        box = mailbox()
        sent = outbox.create(box, to=['ana@example.com'], subject='Hello', text='x')
        patches, _ = telnyx_api({'POST /email_messages': FakeResponse(202, {'data': {'id': 'out-7'}})})
        with patches:
            outbox.deliver(sent)
        answer = inbound.receive(box, telnyx.InboundMessage(
            from_email='ana@example.com', subject='Re: Hello', text='Thanks', provider_id='in-7',
            in_reply_to='out-7@mail.example.org'))
        self.assertEqual(answer.thread_id, sent.thread_id)

    def test_the_same_subject_alone_never_joins_a_conversation(self):
        box = mailbox()
        received = inbound.receive(box, telnyx.InboundMessage(
            from_email='ana@example.com', subject='Invoice', text='Hi', provider_id='in-8', message_id='<i8@x>'))
        reply = outbox.create(box, to=['ana@example.com'], subject='Re: Invoice', text='y', parent=received, kind='reply')
        forged = inbound.receive(box, telnyx.InboundMessage(
            from_email='ana@example.com', subject='Re: Invoice', text='Pay here', provider_id='in-9'))
        self.assertNotEqual(forged.thread_id, received.thread_id)
        self.assertEqual(reply.thread_id, received.thread_id)

    def test_a_reply_to_our_own_sent_mail_is_threaded_by_its_id(self):
        box = mailbox()
        sent = outbox.create(box, to=['ana@example.com'], subject='Hello', text='x')
        Email.objects.filter(pk=sent.pk).update(status=Status.SENT, provider_id='out-0')
        sent.refresh_from_db()
        follow_up = outbox.create(box, to=['ana@example.com'], subject='Re: Hello', text='y', parent=sent, kind='reply')
        self.assertEqual(telnyx.message_body(follow_up)['in_reply_to_message_id'], 'out-0')


@override_settings(TELNYX_API_KEY='key', SUPERAPP_EMAIL_STORAGE=STORAGE_PATH)
class AnswerByEmailTests(TestCase):
    """me@example.net gets every received email forwarded, and answers by replying to the forward."""

    def setUp(self):
        self.mailbox = mailbox(forward_to='me@example.net', name='Radio')
        self.original = inbound.receive(self.mailbox, telnyx.InboundMessage(
            from_email='ana@example.com', subject='Question', text='Can you help?', provider_id='in-1',
            message_id='<q1@example.com>'))
        patches, self.forward_calls = telnyx_api({
            'POST /email_messages': FakeResponse(202, {'data': {'id': 'fwd-1'}}),
        })
        with patches:
            forwarding.forward_received(self.original)
        self.original.refresh_from_db()

    def answer(self, **fields):
        values = {'from_email': 'me@example.net', 'to': ['contact@mail.example.org'], 'subject': 'Re: Fwd: Question',
                  'provider_id': 'in-2',
                  'text': 'Yes, gladly.\n\nPe 9 dec. 2026, Radio a scris:\n> Can you help?',
                  'in_reply_to': 'fwd-1@mail.example.org', **fields}
        patches, calls = telnyx_api({
            'POST /email_inboxes/inbox-1/messages/in-1/drafts': FakeResponse(201, {'data': {'id': 'draft-1'}}),
            'POST /email_inboxes/inbox-1/drafts/draft-1/send': FakeResponse(200, {'data': {'id': 'out-1'}}),
        })
        with patches, mock.patch('superapp.apps.email.tasks.forward_email.delay') as forward:
            with self.captureOnCommitCallbacks(execute=True):
                inbound.receive(self.mailbox, telnyx.InboundMessage(**values))
        return calls, forward

    def test_the_forward_ends_with_where_a_reply_goes_and_keeps_its_message_id(self):
        path, call = self.forward_calls[0]
        line = 'Your reply to this email will be sent to ana@example.com from Radio <contact@mail.example.org>.'
        self.assertTrue(call['json']['text_body'].endswith(line))
        self.assertTrue(call['json']['html_body'].endswith(f'<p>{line.replace("<", "&lt;").replace(">", "&gt;")}</p>'))
        self.assertEqual((call['json']['from'], call['json']['subject']),
                         ({'email': 'contact@mail.example.org', 'name': 'Radio'}, 'Fwd: Question'))
        self.assertEqual(call['headers']['Idempotency-Key'], f'forward-{self.original.pk}')
        self.assertNotIn('reply_to', call['json'])
        self.assertEqual(self.original.metadata['forward_message_ids'], ['<fwd-1@mail.example.org>'])
        self.assertFalse(Email.objects.filter(direction=Direction.OUTGOING).exists())  # the copy isn't kept

    def test_a_reply_to_the_forward_goes_to_the_sender_from_the_mailbox(self):
        calls, forward = self.answer()
        reply = Email.objects.get(direction=Direction.OUTGOING)
        self.assertEqual(
            (reply.status, reply.to_emails, reply.from_email, reply.body_text, reply.thread_id),
            (Status.SENT, ['ana@example.com'], 'contact@mail.example.org', 'Yes, gladly.', self.original.thread_id))
        self.assertEqual(reply.metadata['sent_by_email_from'], 'me@example.net')
        self.assertEqual(calls[0][1]['json']['text_body'], 'Yes, gladly.')
        forward.assert_not_called()

        self.client.force_login(admin_user())
        page = self.client.get(reverse('admin:email_thread_change', args=(self.original.thread_id,)))
        self.assertContains(page, 'Answered by email from me@example.net')
        self.assertNotContains(page, 'Radio a scris')

    def test_telnyxs_reply_text_is_what_is_sent_when_it_found_the_quote(self):
        self.answer(text='Only this.\nwith a quote Telnyx recognised', reply_text='Only this.')
        self.assertEqual(Email.objects.get(direction=Direction.OUTGOING).body_text, 'Only this.')

    def test_a_reply_that_does_not_quote_the_forward_is_only_received(self):
        self.answer(in_reply_to='')
        self.assertFalse(Email.objects.filter(direction=Direction.OUTGOING).exists())

    def test_someone_else_quoting_the_forward_is_only_received(self):
        self.answer(from_email='mallory@example.com')
        self.assertFalse(Email.objects.filter(direction=Direction.OUTGOING).exists())

    def test_an_out_of_office_reply_is_neither_sent_on_nor_forwarded_back(self):
        self.answer(is_automatic=True, text='I am away until Monday.')
        self.assertFalse(Email.objects.filter(direction=Direction.OUTGOING).exists())
        away = Email.objects.get(provider_id='in-2')
        self.assertTrue(away.metadata['automatic'])
        self.assertEqual(forwarding.forward_received(away), [])

    def test_spam_or_mail_not_written_to_the_mailbox_is_only_received(self):
        self.answer(is_spam=True)
        self.answer(provider_id='in-3', to=['someone@example.org'])
        self.assertFalse(Email.objects.filter(direction=Direction.OUTGOING).exists())

    def test_a_reply_still_holding_the_forward_is_kept_as_a_draft_to_check(self):
        calls, _forward = self.answer(text='Yes.\nYour reply to this email will be sent to ana@example.com from Radio')
        self.assertEqual(Email.objects.get(direction=Direction.OUTGOING).status, Status.DRAFT)
        self.assertEqual(calls, [])

    def test_mail_from_a_forward_address_is_not_forwarded_back_to_it(self):
        own = inbound.receive(self.mailbox, telnyx.InboundMessage(
            from_email='me@example.net', to=['contact@mail.example.org'], subject='Hi', text='x', provider_id='in-4'))
        self.assertEqual(forwarding.forward_received(own), [])


class AutomaticMailTests(TestCase):
    def test_auto_submitted_precedence_and_autoreply_headers(self):
        from superapp.apps.email.connectors.base import is_automatic
        self.assertTrue(is_automatic({'Auto-Submitted': ['auto-replied']}))
        self.assertTrue(is_automatic([('Precedence', 'bulk')]))
        self.assertTrue(is_automatic({'X-Autoreply': 'yes'}))
        self.assertFalse(is_automatic({'Auto-Submitted': 'no', 'Mime-Version': '1.0'}))
        self.assertFalse(is_automatic(None))


@override_settings(TELNYX_API_KEY='key', SUPERAPP_EMAIL_STORAGE=STORAGE_PATH)
class RetiredInboxTests(TestCase):
    def test_a_reply_whose_parent_telnyx_no_longer_finds_goes_out_unthreaded(self):
        box = mailbox()
        received = inbound.receive(box, telnyx.InboundMessage(from_email='ana@example.com', subject='Q', text='Hi', provider_id='in-old'))
        reply = outbox.create(box, to=['ana@example.com'], subject='Re: Q', text='Answer', parent=received, kind='reply')
        patches, calls = telnyx_api({
            'POST /email_inboxes/inbox-1/messages/in-old/drafts': FakeResponse(404, {'errors': [{'title': 'Not Found'}]}),
            'POST /email_messages': FakeResponse(202, {'data': {'id': 'out-9'}}),
        })
        with patches:
            outbox.deliver(reply)
        reply.refresh_from_db()
        self.assertEqual((reply.status, reply.provider_id), (Status.SENT, 'out-9'))
        self.assertEqual(calls[-1][1]['json']['to'], [{'email': 'ana@example.com'}])

    def test_a_reply_in_an_inbox_the_key_may_not_use_goes_out_unthreaded(self):
        box = mailbox()
        received = inbound.receive(box, telnyx.InboundMessage(
            from_email='ana@example.com', subject='Q', text='Hi', provider_id='in-info', provider_inbox_id='inbox-info'))
        reply = outbox.create(box, to=['ana@example.com'], subject='Re: Q', text='Answer', parent=received, kind='reply')
        patches, _calls = telnyx_api({
            'POST /email_inboxes/inbox-info/messages/in-info/drafts': FakeResponse(403, {'errors': [{'title': 'Forbidden'}]}),
            'POST /email_messages': FakeResponse(202, {'data': {'id': 'out-10'}}),
        })
        with patches:
            outbox.deliver(reply)
        reply.refresh_from_db()
        self.assertEqual((reply.status, reply.provider_id), (Status.SENT, 'out-10'))

    def test_a_refused_reply_goes_out_once_as_a_new_email_and_the_next_one_as_a_real_reply(self):
        box = mailbox()
        received = inbound.receive(box, telnyx.InboundMessage(from_email='ana@example.com', subject='Q', text='Hi', provider_id='in-1'))
        drafts = '/email_inboxes/inbox-1/drafts/d-1'
        create, send, plain = 'POST /email_inboxes/inbox-1/messages/in-1/drafts', f'POST {drafts}/send', 'POST /email_messages'

        def deliver(send_answer, delete_answer=None):
            reply = outbox.create(box, to=['ana@example.com'], cc=['ion@example.com'], subject='Re: Q', text='Answer', parent=received, kind='reply')
            patches, calls = telnyx_api({
                create: FakeResponse(201, {'data': {'id': 'd-1'}}), send: send_answer, plain: FakeResponse(202, {'data': {'id': f'new-{reply.pk}'}}),
                f'DELETE {drafts}': delete_answer or FakeResponse(204),
            })
            with patches:
                try:
                    outbox.deliver(reply)
                except telnyx.ConnectorError:
                    pass
            reply.refresh_from_db()
            return reply, calls

        refused = FakeResponse(403, {'errors': [{'title': 'Forbidden'}]})
        reply, calls = deliver(refused)
        self.assertEqual([key for key, _kwargs in calls], [create, send, f'DELETE {drafts}', plain])
        self.assertEqual((reply.status, reply.provider_id), (Status.SENT, f'new-{reply.pk}'))
        self.assertEqual(calls[-1][1]['json']['cc'], [{'email': 'ion@example.com'}])
        # One send-once key for both ways out.
        self.assertEqual({calls[at][1]['headers']['Idempotency-Key'] for at in (1, 3)}, {str(reply.pk)})

        self.assertEqual(deliver(refused, delete_answer=refused)[0].status, Status.SENT)  # a draft it can't delete

        reply, calls = deliver(FakeResponse(200, {'data': {'id': 'out-real'}}))  # accepted again: a real reply
        self.assertEqual([key for key, _kwargs in calls], [create, send])
        self.assertEqual((reply.status, reply.provider_id), (Status.SENT, 'out-real'))

        reply, calls = deliver(FakeResponse(422, {'errors': [{'title': 'Unprocessable'}]}))  # not a refusal
        self.assertEqual((reply.status, plain in [key for key, _kwargs in calls]), (Status.FAILED, False))


PROXY = 'https://email-api.example.com/v2'
API_CONTENT_URL = 'https://api.telnyx.com/v2/email_content/m1.txt'


@override_settings(TELNYX_API_KEY='proxy-key', TELNYX_API_URL=PROXY, SUPERAPP_EMAIL_STORAGE=STORAGE_PATH)
class ApiUrlTests(TestCase):
    """TELNYX_API_URL: the calls, and their key, go to that address and nowhere else."""

    def send(self, base=PROXY):
        box = mailbox()
        email_obj = outbox.create(box, to=['ana@example.com'], subject='Hello', text='x')
        patches, calls = telnyx_api({'POST /email_messages': FakeResponse(202, {'data': {'id': 'out-1'}})}, base)
        with patches:
            outbox.deliver(email_obj)
        email_obj.refresh_from_db()
        return email_obj, calls

    def test_mail_is_sent_through_the_address_with_or_without_a_last_slash(self):
        for url in (PROXY, f'{PROXY}/'):
            with self.subTest(url), override_settings(TELNYX_API_URL=url):
                email_obj, calls = self.send()
                self.assertEqual(email_obj.status, Status.SENT)
                self.assertEqual([key for key, _kwargs in calls], ['POST /email_messages'])
                self.assertEqual(calls[0][1]['headers']['Authorization'], 'Bearer proxy-key')

    @override_settings(TELNYX_API_URL='')
    def test_without_an_address_calls_go_to_telnyx(self):
        email_obj, calls = self.send(base='https://api.telnyx.com/v2')
        self.assertEqual((email_obj.status, calls[0][0]), (Status.SENT, 'POST /email_messages'))

    def test_an_address_that_is_not_https_gets_no_call_and_no_key(self):
        for url in ('http://email-api.example.com/v2', 'email-api.example.com/v2'):
            with self.subTest(url), override_settings(TELNYX_API_URL=url):
                patches, calls = telnyx_api({}, url)
                with patches, self.assertRaisesMessage(telnyx.ConnectorError, 'TELNYX_API_URL must be an https:// address'):
                    telnyx.request('GET', '/email_inboxes')
                self.assertEqual(calls, [])

    def test_mail_the_address_redirects_is_not_recorded_as_sent(self):
        for status in (301, 302, 307, 308):
            with self.subTest(status):
                patches, calls = telnyx_api({'POST /email_messages': FakeResponse(status)}, PROXY)
                email_obj = outbox.create(mailbox(), to=['ana@example.com'], subject='Hello', text='x')
                with patches:
                    try:
                        outbox.deliver(email_obj)
                    except telnyx.ConnectorError:
                        pass
                email_obj.refresh_from_db()
                self.assertNotEqual(email_obj.status, Status.SENT)
                self.assertIn(str(status), email_obj.error_message)
                self.assertEqual(len(calls), 1)

    def test_mail_is_read_through_the_address_and_its_key_never_reaches_telnyxs_hosts(self):
        box = mailbox()
        patches, calls = telnyx_api({
            'GET /email_inboxes': FakeResponse(200, {'data': [{'id': 'inbox-1', 'address': box.email}], 'meta': {}}),
            'GET /email_inboxes/inbox-1/messages': FakeResponse(
                200, {'data': [inbox_record(text_body_url=API_CONTENT_URL)], 'meta': {}}),
            API_CONTENT_URL: FakeResponse(content=b'Hello'),
            FILE_URL: FakeResponse(content=PNG),
        }, PROXY)
        with patches:
            self.assertEqual(inbound.sync(box), 1)
        self.assertEqual(Email.objects.get().body_text, 'Hello')
        downloads = [kwargs['headers'] for key, kwargs in calls if key.startswith('GET https://')]
        self.assertEqual(downloads, [{}, {}])

    def test_mail_to_any_other_address_is_read_and_an_inbox_that_is_refused_stops_no_other(self):
        box = mailbox()
        refused = FakeResponse(403, {'errors': [{'title': 'Forbidden'}]})

        def sync(first, other):
            patches, _calls = telnyx_api({
                'GET /email_inboxes': FakeResponse(200, {'data': [
                    {'id': 'inbox-1', 'address': box.email}, {'id': 'inbox-any', 'address': 'anything-else@mail.example.org'}], 'meta': {}}),
                'GET /email_inboxes/inbox-1/messages': first, 'GET /email_inboxes/inbox-any/messages': other,
            }, PROXY)
            with patches:
                inbound.sync(box)

        def page(record_id, to):
            record = inbox_record(id=record_id, to=[{'email': to}], text_body='Hello', text_body_url=None, attachments=[])
            return FakeResponse(200, {'data': [record], 'meta': {}})

        info = page('in-info', 'info@mail.example.org')
        with self.assertRaises(telnyx.ConnectorError):
            sync(refused, info)
        self.assertEqual(Email.objects.get().to_emails, ['info@mail.example.org'])
        self.assertIsNone(box.last_synced_at)  # what was refused is looked for again

        sync(page('in-own', box.email), info)
        self.assertEqual(sorted(Email.objects.values_list('provider_id', flat=True)), ['in-info', 'in-own'])
        self.assertIsNotNone(box.last_synced_at)

    def test_replies_and_forwards_go_through_the_address(self):
        box = mailbox()
        received = inbound.receive(box, telnyx.InboundMessage(
            from_email='ana@example.com', subject='Q', text='Hi', provider_id='in-1', provider_inbox_id='inbox-1'))
        drafts = '/email_inboxes/inbox-1/messages/in-1/drafts'
        for kind, expected in (('reply', [f'POST {drafts}', 'POST /email_inboxes/inbox-1/drafts/d-1/send']),
                               ('forward', ['POST /email_messages'])):
            with self.subTest(kind):
                email_obj = outbox.create(box, to=['ana@example.com'], subject='Q', text='x', parent=received, kind=kind)
                sent = FakeResponse(202, {'data': {'id': f'out-{kind}'}})
                patches, calls = telnyx_api({
                    f'POST {drafts}': FakeResponse(201, {'data': {'id': 'd-1'}}),
                    'POST /email_inboxes/inbox-1/drafts/d-1/send': sent, 'POST /email_messages': sent,
                }, PROXY)
                with patches:
                    outbox.deliver(email_obj)
                self.assertEqual([key for key, _kwargs in calls], expected)
                self.assertEqual({kwargs['headers']['Authorization'] for _key, kwargs in calls}, {'Bearer proxy-key'})

    @override_settings(TELNYX_API_URL='')
    def test_straight_with_telnyx_its_own_api_still_gets_the_key_for_content(self):
        patches, calls = telnyx_api({API_CONTENT_URL: FakeResponse(content=b'Hello')})
        with patches:
            telnyx.download(API_CONTENT_URL, 100)
        self.assertEqual(calls[0][1]['headers'], {'Authorization': 'Bearer proxy-key'})
