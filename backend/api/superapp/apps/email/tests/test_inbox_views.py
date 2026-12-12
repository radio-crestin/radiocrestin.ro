from contextlib import contextmanager
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from superapp.apps.email import tasks
from superapp.apps.email.connectors import SendResult
from superapp.apps.email.models import Direction, Email, Kind, Status
from superapp.apps.email.services import attachments, inbound, outbox
from superapp.apps.email.tests.helpers import STORAGE_PATH, admin_user, mailbox

PNG = b'\x89PNG\r\n\x1a\n' + b'0' * 64


@contextmanager
def sending_in_background():
    """Holds the background send until the test calls started(), then runs it as the worker would."""
    queued = []

    def started():
        while queued:
            tasks.send_email(queued.pop(0))

    with mock.patch('superapp.apps.email.services.outbox.transaction.on_commit', side_effect=lambda callback: callback()), \
            mock.patch('superapp.apps.email.tasks.send_email.delay', side_effect=queued.append):
        yield started


@override_settings(SUPERAPP_EMAIL_STORAGE=STORAGE_PATH)
class InboxTests(TestCase):
    def setUp(self):
        self.mailbox = mailbox()
        self.client.force_login(admin_user())
        self.received = inbound.record(
            self.mailbox, from_email='ana@example.com', from_name='Ana', subject='Hello',
            html='<p onclick="x()">Hi <b>team</b><script>alert(1)</script></p>',
        )
        self.thread = self.received.thread

    def test_the_inbox_lists_unread_conversations(self):
        response = self.client.get(reverse('admin:email_thread_changelist'))
        self.assertContains(response, 'ana@example.com')
        self.assertContains(response, 'is-unread')

    def test_a_conversation_shows_safe_content_and_is_then_read(self):
        response = self.client.get(reverse('admin:email_thread_change', args=(self.thread.pk,)))
        self.assertContains(response, 'Hi <b>team</b>')
        self.assertNotContains(response, 'alert(1)')
        self.assertNotContains(response, 'onclick')
        self.thread.refresh_from_db()
        self.assertEqual(self.thread.unread_count, 0)

    def test_a_reply_to_that_is_not_the_sender_is_shown(self):
        Email.objects.filter(pk=self.received.pk).update(reply_to_emails=['someone-else@example.net'])
        response = self.client.get(reverse('admin:email_thread_change', args=(self.thread.pk,)))
        self.assertContains(response, 'Replies go to someone-else@example.net')

    def test_archive_and_spam(self):
        url = reverse('admin:email_thread_change', args=(self.thread.pk,))
        self.client.post(url, {'action': 'archive'})
        self.thread.refresh_from_db()
        self.assertTrue(self.thread.is_archived)
        self.client.post(url, {'action': 'spam'})
        self.thread.refresh_from_db()
        self.assertTrue(self.thread.is_spam)
        listing = self.client.get(reverse('admin:email_thread_changelist'))
        self.assertNotContains(listing, 'ana@example.com')

    def test_a_rows_archive_button_archives_it_and_stays_on_the_page(self):
        listing = reverse('admin:email_thread_changelist') + '?folder=inbox&q=Hello'
        response = self.client.post(listing, {'quick': f'archive:{self.thread.pk}'})
        self.assertRedirects(response, listing, fetch_redirect_response=False)
        self.thread.refresh_from_db()
        self.assertTrue(self.thread.is_archived)
        self.client.post(listing, {'quick': f'unarchive:{self.thread.pk}'})
        self.thread.refresh_from_db()
        self.assertFalse(self.thread.is_archived)

    def test_checked_conversations_are_marked_read_then_unread(self):
        other = inbound.record(self.mailbox, from_email='ion@example.com', subject='Other', text='Hi').thread
        listing = reverse('admin:email_thread_changelist')
        self.client.post(listing, {'action': 'read', 'thread': [self.thread.pk, other.pk]})
        self.thread.refresh_from_db(); other.refresh_from_db()
        self.assertEqual((self.thread.unread_count, other.unread_count), (0, 0))
        self.client.post(listing, {'action': 'unread', 'thread': [other.pk]})
        self.thread.refresh_from_db(); other.refresh_from_db()
        self.assertEqual((self.thread.unread_count, other.unread_count), (0, 1))

    def test_the_list_names_who_wrote_and_how_many_emails(self):
        reply = outbox.create(self.mailbox, to=['ana@example.com'], subject='Re: Hello', text='Hi Ana',
                              parent=self.received, kind=Kind.REPLY)
        Email.objects.filter(pk=reply.pk).update(status=Status.SENT)
        response = self.client.get(reverse('admin:email_thread_changelist'))
        self.assertContains(response, '>Ana, me</span>')
        self.assertContains(response, '<span class="mail-n">2</span>')

    def test_reply_is_sent_in_the_conversation(self):
        url = reverse('admin:email_thread_compose') + f'?reply={self.received.pk}'
        form = self.client.get(url)
        self.assertContains(form, 'Re: Hello')
        with sending_in_background() as started, \
                mock.patch('superapp.apps.email.connectors.send', return_value=SendResult(provider_id='p1')) as send:
            response = self.client.post(url, {
                'mailbox': self.mailbox.pk, 'to': 'ana@example.com', 'cc': '', 'bcc': '', 'subject': 'Re: Hello',
                'body': '<p>Sure, <b>yes</b><img src=x onerror=alert(1)></p>', 'kind': Kind.REPLY,
                'files': SimpleUploadedFile('photo.png', PNG, 'image/png'), 'action': 'send',
            })
            queued = Email.objects.get(parent=self.received)
            # The page goes straight to the conversation, at the reply, before the provider is called.
            self.assertRedirects(response, reverse('admin:email_thread_change', args=(self.thread.pk,)) + f'#m-{queued.pk}',
                                 fetch_redirect_response=False)
            self.assertEqual((queued.status, send.call_count), (Status.QUEUED, 0))
            started()
        reply = send.call_args.args[0]
        self.assertEqual((reply.thread_id, reply.parent_id, reply.status), (self.thread.pk, self.received.pk, Status.SENT))
        self.assertEqual(reply.body_html, '<p>Sure, <b>yes</b></p>')
        self.assertEqual(reply.attachments.get().filename, 'photo.png')

    def test_save_a_draft_then_send_it(self):
        compose = reverse('admin:email_thread_compose')
        response = self.client.post(compose, {
            'mailbox': self.mailbox.pk, 'to': 'ion@example.com', 'subject': 'Plan', 'body': 'Draft text',
            'action': 'save',
        })
        draft = Email.objects.get(status=Status.DRAFT)
        self.assertRedirects(response, reverse('admin:email_thread_compose_draft', args=(draft.pk,)))
        drafts = self.client.get(reverse('admin:email_thread_changelist') + '?folder=drafts')
        self.assertContains(drafts, 'Plan')
        with sending_in_background() as started, \
                mock.patch('superapp.apps.email.connectors.send', return_value=SendResult(provider_id='p2')):
            self.client.post(reverse('admin:email_thread_compose_draft', args=(draft.pk,)), {
                'mailbox': self.mailbox.pk, 'to': 'ion@example.com', 'subject': 'Plan', 'body': 'Final',
                'action': 'send',
            })
            started()
        draft.refresh_from_db()
        self.assertEqual((draft.status, draft.body_text), (Status.SENT, 'Final'))

    def test_the_conversation_shows_an_email_on_its_way_until_it_is_delivered(self):
        reply = outbox.create(self.mailbox, to=['ana@example.com'], subject='Re: Hello', text='Hi',
                              parent=self.received, kind=Kind.REPLY)
        status_url = reverse('admin:email_thread_status', args=(self.thread.pk,))
        page = self.client.get(reverse('admin:email_thread_change', args=(self.thread.pk,)))
        self.assertContains(page, f'data-mail-status="{reply.pk}" data-mail-waiting')
        self.assertContains(page, 'Sending…')
        self.assertEqual(self.client.get(status_url).json()['emails'],
                         [{'id': str(reply.pk), 'status': 'queued', 'label': 'Sending…', 'waiting': True}])
        Email.objects.filter(pk=reply.pk).update(status=Status.SENT, sent_at=timezone.now())
        self.assertEqual(self.client.get(status_url).json()['emails'][0]['waiting'], True)  # Telnyx reports delivery
        Email.objects.filter(pk=reply.pk).update(status=Status.DELIVERED)
        self.assertEqual(self.client.get(status_url).json()['emails'][0], {
            'id': str(reply.pk), 'status': 'delivered', 'label': 'Delivered', 'waiting': False})

    def test_send_again_queues_a_failed_email(self):
        failed = outbox.create(self.mailbox, to=['ana@example.com'], subject='Re: Hello', text='Hi',
                               parent=self.received, kind=Kind.REPLY)
        Email.objects.filter(pk=failed.pk).update(status=Status.FAILED, error_message='Telnyx said no')
        with sending_in_background() as started, \
                mock.patch('superapp.apps.email.connectors.send', return_value=SendResult(provider_id='p3')):
            response = self.client.post(reverse('admin:email_thread_change', args=(self.thread.pk,)),
                                        {'action': 'retry', 'email': failed.pk})
            failed.refresh_from_db()
            self.assertEqual((failed.status, failed.error_message), (Status.QUEUED, ''))
            self.assertTrue(response['Location'].endswith(f'#m-{failed.pk}'))
            started()
        failed.refresh_from_db()
        self.assertEqual(failed.status, Status.SENT)

    def test_bad_addresses_are_refused(self):
        response = self.client.post(reverse('admin:email_thread_compose'), {
            'mailbox': self.mailbox.pk, 'to': 'not an address', 'subject': 'x', 'body': 'y', 'action': 'send',
        })
        self.assertContains(response, 'not an email address')
        self.assertFalse(Email.objects.filter(direction=Direction.OUTGOING).exists())

    def test_attachments_download_and_only_real_images_show_inline(self):
        image = attachments.save(self.received, filename='a.png', content=PNG, content_type='image/png')
        fake = attachments.save(self.received, filename='b.png', content=b'<svg onload=alert(1)>', content_type='image/png')
        url = reverse('admin:email_attachment', args=(image.pk,))
        inline = self.client.get(url + '?inline=1')
        self.assertEqual(inline['Content-Type'], 'image/png')
        self.assertEqual(inline['X-Content-Type-Options'], 'nosniff')
        self.assertIn('sandbox', inline['Content-Security-Policy'])
        disguised = self.client.get(reverse('admin:email_attachment', args=(fake.pk,)) + '?inline=1')
        self.assertEqual(disguised['Content-Type'], 'application/octet-stream')
        self.assertIn('attachment', disguised['Content-Disposition'])

    def test_people_without_permission_see_nothing(self):
        staff = get_user_model().objects.create_user(email='nobody@example.org', password='x')
        staff.is_staff = True
        staff.save()
        self.client.force_login(staff)
        response = self.client.get(reverse('admin:email_thread_change', args=(self.thread.pk,)))
        self.assertIn(response.status_code, (302, 403))
        self.client.post(reverse('admin:email_thread_changelist'), {'quick': f'archive:{self.thread.pk}'})
        self.thread.refresh_from_db()
        self.assertFalse(self.thread.is_archived)
