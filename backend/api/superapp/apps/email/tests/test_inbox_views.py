from contextlib import contextmanager
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import formats, timezone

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

    def list_url(self, query=''):
        return reverse('admin:email_thread_changelist') + (f'?{query}' if query else '')

    def page_url(self):
        return reverse('admin:email_thread_change', args=(self.thread.pk,))

    def test_the_inbox_lists_unread_conversations(self):
        response = self.client.get(self.list_url())
        self.assertEqual(response.context['ui_page'].title, 'Inbox')
        self.assertContains(response, 'Ana')
        self.assertContains(response, '<span class="font-semibold">Hello</span>', html=True)  # unread: bold
        self.assertContains(response, 'el-notif-dot')

    def test_each_folder_is_a_view_titled_with_its_name(self):
        for folder, title in (('inbox', 'Inbox'), ('drafts', 'Drafts'), ('sent', 'Sent'), ('archive', 'Archive'),
                              ('spam', 'Spam')):
            response = self.client.get(self.list_url(f'view={folder}'))
            self.assertEqual(response.context['ui_page'].title, title, folder)
            self.assertEqual(response.context['title'], title, folder)  # the browser tab too
        # The old inbox's links still open their folder.
        self.assertRedirects(self.client.get(self.list_url('folder=archive')), self.list_url('view=archive'),
                             fetch_redirect_response=False)

    def test_an_empty_folder_says_so(self):
        response = self.client.get(self.list_url('view=drafts'))
        self.assertContains(response, 'Nothing in Drafts.')
        self.assertContains(response, 'el-dt-empty-state')
        self.assertNotContains(response, 'el-dt-noresults')  # not "No results": nothing narrowed it

    def test_compose_is_the_page_s_primary_button(self):
        response = self.client.get(self.list_url())
        self.assertEqual(response.context['ui_page'].primary.href, reverse('admin:email_thread_compose'))
        self.assertNotContains(response, reverse('admin:email_thread_changelist') + 'export/')

    def test_a_conversation_shows_safe_content_and_is_then_read(self):
        response = self.client.get(self.page_url())
        self.assertContains(response, 'Hi <b>team</b>')
        self.assertNotContains(response, 'alert(1)')
        self.assertNotContains(response, 'onclick')
        self.thread.refresh_from_db()
        self.assertEqual(self.thread.unread_count, 0)

    def test_a_conversation_s_title_is_its_subject_and_its_crumb_its_folder(self):
        response = self.client.get(self.page_url())
        page = response.context['ui_page']
        self.assertEqual((page.title, [str(crumb.label) for crumb in page.crumbs]), ('Hello', ['Inbox']))
        self.assertContains(response, 'Hello', count=2)  # the title and the browser tab: never again in the card
        self.thread.is_archived = True
        self.thread.save()
        page = self.client.get(self.page_url()).context['ui_page']
        self.assertEqual([str(crumb.label) for crumb in page.crumbs], ['Archive'])
        self.assertEqual(page.crumbs[0].href, self.list_url('view=archive'))
        self.assertEqual(page.badges, [('neutral', 'Archived')])

    def test_the_rail_says_when_the_first_email_came(self):
        # Not when the conversation was stored: a sync stores mail later than it arrived.
        came = timezone.now() - timedelta(days=3)
        Email.objects.filter(pk=self.received.pk).update(received_at=came)
        rows = {str(row.label): row.value for row in self.client.get(self.page_url()).context['ui_details_rows']}
        self.assertEqual(rows['Started'], formats.date_format(timezone.localtime(came), 'DATETIME_FORMAT'))

    def test_the_browser_s_prefetch_does_not_read_a_conversation(self):
        response = self.client.get(self.page_url(), headers={'Sec-Purpose': 'prefetch;prerender'})
        self.assertEqual(response.status_code, 503)
        self.thread.refresh_from_db()
        self.assertEqual(self.thread.unread_count, 1)

    def test_a_reply_to_that_is_not_the_sender_is_shown(self):
        Email.objects.filter(pk=self.received.pk).update(reply_to_emails=['someone-else@example.net'])
        response = self.client.get(self.page_url())
        self.assertContains(response, 'Replies go to someone-else@example.net')

    def test_archive_and_spam_from_the_conversation(self):
        archive = reverse('admin:email_thread_move', args=(self.thread.pk, 'archive'))
        self.assertEqual(self.client.get(archive).status_code, 405)  # only a POST moves it
        response = self.client.post(archive, headers={'Referer': f'http://testserver{self.page_url()}'})
        self.assertRedirects(response, self.list_url('view=inbox'), fetch_redirect_response=False)
        self.thread.refresh_from_db()
        self.assertTrue(self.thread.is_archived)
        self.client.post(reverse('admin:email_thread_move', args=(self.thread.pk, 'spam')))
        self.thread.refresh_from_db()
        self.assertTrue(self.thread.is_spam)
        listing = self.client.get(self.list_url())
        self.assertNotContains(listing, 'ana@example.com')
        self.assertContains(self.client.get(self.list_url('view=spam')), 'Hello')

    def test_the_old_inbox_s_actions_still_move_a_conversation(self):
        self.client.post(self.page_url(), {'action': 'archive'})
        self.thread.refresh_from_db()
        self.assertTrue(self.thread.is_archived)
        self.client.post(self.page_url(), {'action': 'unarchive'})
        self.thread.refresh_from_db()
        self.assertFalse(self.thread.is_archived)

    def test_a_conversation_s_actions_follow_its_folder(self):
        def labels():
            return [str(action.label) for action in self.client.get(self.page_url()).context['ui_header_actions'].buttons]

        self.assertEqual(labels(), ['Reply', 'Archive', 'Report spam'])
        self.thread.is_archived = True
        self.thread.save()
        self.assertEqual(labels(), ['Reply', 'Move to Inbox', 'Report spam'])
        self.thread.is_spam = True
        self.thread.save()
        self.assertEqual(labels(), ['Reply', 'Not spam'])

    def test_checked_conversations_are_marked_read_then_unread(self):
        other = inbound.record(self.mailbox, from_email='ion@example.com', subject='Other', text='Hi').thread
        listing = self.list_url()
        self.client.post(listing, {'action': 'mark_read', '_selected_action': [self.thread.pk, other.pk]})
        self.thread.refresh_from_db(); other.refresh_from_db()
        self.assertEqual((self.thread.unread_count, other.unread_count), (0, 0))
        self.client.post(listing, {'action': 'mark_unread', '_selected_action': [other.pk]})
        self.thread.refresh_from_db(); other.refresh_from_db()
        self.assertEqual((self.thread.unread_count, other.unread_count), (0, 1))
        self.client.post(listing, {'action': 'archive', '_selected_action': [other.pk]})
        other.refresh_from_db()
        self.assertTrue(other.is_archived)

    def test_the_bulk_bar_offers_what_fits_the_folder(self):
        def offered(folder):
            return [action['name'] for action in self.client.get(self.list_url(f'view={folder}')).context['ui_bulk_actions']]

        self.assertEqual(offered('inbox'), ['archive', 'report_spam', 'mark_read', 'mark_unread'])
        self.assertEqual(offered('archive'), ['move_to_inbox', 'report_spam', 'mark_read', 'mark_unread'])
        self.assertEqual(offered('spam'), ['not_spam', 'mark_read', 'mark_unread'])

    def test_the_list_names_who_wrote_and_how_many_emails(self):
        reply = outbox.create(self.mailbox, to=['ana@example.com'], subject='Re: Hello', text='Hi Ana',
                              parent=self.received, kind=Kind.REPLY)
        Email.objects.filter(pk=reply.pk).update(status=Status.SENT)
        response = self.client.get(self.list_url())
        self.assertContains(response, 'Ana, me <span class="font-normal text-text-3">2</span>')
        # In Sent, whom we wrote to, by the name their email gave.
        self.assertContains(self.client.get(self.list_url('view=sent')), 'To: Ana <span')

    def test_search_finds_a_conversation_by_its_emails(self):
        inbound.record(self.mailbox, from_email='ion@example.com', subject='Other', text='Programul de duminică')
        response = self.client.get(self.list_url('q=duminic'))
        self.assertContains(response, 'Other')
        self.assertNotContains(response, '>Hello<')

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
        drafts = self.client.get(reverse('admin:email_thread_changelist') + '?view=drafts')
        self.assertContains(drafts, 'Plan')
        self.assertContains(drafts, '>Draft<')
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
            response = self.client.post(reverse('admin:email_thread_email', args=(self.thread.pk,)),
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
        self.client.post(reverse('admin:email_thread_move', args=(self.thread.pk, 'archive')))
        self.client.post(reverse('admin:email_thread_changelist'), {'action': 'archive', '_selected_action': [self.thread.pk]})
        self.thread.refresh_from_db()
        self.assertFalse(self.thread.is_archived)
