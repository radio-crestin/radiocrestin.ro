from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from superapp.apps.email.models import Direction, Mailbox
from superapp.apps.email.tests.helpers import STORAGE_PATH

from ..models import ContactKind, ContactMessage
from ..services import contact_inbox
from ..tasks.notify_contact_message import notify_contact_message


@override_settings(SUPERAPP_EMAIL_STORAGE=STORAGE_PATH)
class ContactInboxTests(TestCase):
    def setUp(self):
        self.message = ContactMessage.objects.create(
            kind=ContactKind.GENERAL, subject='The app', name='Ana', email='ana@example.com', message='Hello!',
        )

    def test_the_migration_made_the_default_mailbox(self):
        mailbox = Mailbox.objects.get(is_default=True)
        self.assertEqual((mailbox.email, mailbox.sending, mailbox.receiving),
                         ('contact@mail.radiocrestin.ro', 'telnyx', 'telnyx'))

    def test_a_contact_message_opens_a_conversation_from_its_sender(self):
        with self.captureOnCommitCallbacks(execute=True):
            result = notify_contact_message(self.message.pk)
        self.assertTrue(result['in_inbox'])
        self.message.refresh_from_db()
        email_obj = self.message.email_thread.emails.get()
        self.assertEqual((email_obj.direction, email_obj.from_email, email_obj.from_name),
                         (Direction.INCOMING, 'ana@example.com', 'Ana'))
        self.assertIn('Hello!', email_obj.body_text)
        self.assertTrue(contact_inbox.record(self.message))
        self.assertEqual(self.message.email_thread.emails.count(), 1)

    def test_the_admin_links_to_the_conversation(self):
        contact_inbox.record(self.message)
        self.message.refresh_from_db()
        user = get_user_model().objects.create_superuser(email='admin@example.com', password='x')
        user.email_verified = timezone.now()
        user.save()
        self.client.force_login(user)
        response = self.client.get(reverse('admin:radio_crestin_contactmessage_change', args=(self.message.pk,)))
        self.assertContains(response, reverse('admin:email_thread_change', args=(self.message.email_thread_id,)))

    def test_without_a_mailbox_nothing_is_recorded(self):
        Mailbox.objects.all().delete()
        self.assertFalse(contact_inbox.record(self.message))
