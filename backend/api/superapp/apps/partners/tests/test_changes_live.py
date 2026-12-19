"""The partner hears when staff apply its changes (services/changes_live.py; the user, 2026-12-19, RADIO-040's
suggestion 5): one email per apply to its login, in Romanian, listing what changed with each station's page and the
portal; nothing applied, nothing sent; a failed send never undoes the apply."""
from unittest.mock import patch

from django.core import mail
from django.test import override_settings
from django.urls import reverse

from superapp.apps.radio_crestin.models import Stations
from superapp.apps.radio_crestin.services import agreement_changes

from ..services import answers, changes_live
from .helpers import PortalTestCase, station_agreement
from .test_portal import EMAILS

QUEUE = 'superapp.apps.partners.tasks.changes_live.send_changes_live_email.delay'


@override_settings(CELERY_TASK_ALWAYS_EAGER=True)
class ChangesLiveEmailTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        with patch(EMAILS):
            self.onboard(station_agreement('radio-unu', 'radio-doi'))
        self.unu, self.doi = (self.agreement.owner.stations.get(slug=slug) for slug in ('radio-unu', 'radio-doi'))
        self.send_changes(self.unu, name='Radio Unu FM', facebook='https://facebook.com/radiounu')
        self.send_changes(self.doi, description='Muzică creștină, zi și noapte.')
        mail.outbox.clear()

    def send_changes(self, station, **changes):
        values = {**answers.station_values(self.agreement, station), **changes}
        with patch(EMAILS):
            self.client.post(reverse('admin:partners_partnerstation_confirm', args=(station.pk,)), values)

    def answer(self):
        self.agreement.refresh_from_db()
        return self.agreement.latest_answer

    def keys(self):
        return {change.key for change in agreement_changes.changes(self.answer())}

    def apply(self, keys):
        with self.captureOnCommitCallbacks(execute=True):
            return agreement_changes.apply(self.answer(), keys, None)

    def test_applying_sends_one_email_to_the_partners_login_with_what_changed(self):
        keys = self.keys()
        self.assertTrue({f'{self.unu.pk}:name', f'{self.unu.pk}:facebook', f'{self.doi.pk}:description'} <= keys)
        self.apply(keys)
        self.assertEqual(len(mail.outbox), 1)  # one per apply, not one per field
        message = mail.outbox[0]
        self.assertEqual(message.to, [self.agreement.partner_account.user.email])
        self.assertEqual(message.subject, 'Modificările pentru Radio Unu FM și Radio Doi sunt live')
        body = message.body
        self.assertIn('Ascultătorii le văd de acum pe site și în aplicații.', body)
        self.assertRegex(body, r'Radio Unu FM\n- \w+: Radio Unu FM')  # its label in Romanian where the .mo is built
        self.assertIn('facebook.com/radiounu', body)
        self.assertIn('Muzică creștină, zi și noapte.', body)
        self.assertIn('Pagina stației: https://www.radiocrestin.ro/radio-unu', body)
        self.assertIn('Pagina stației: https://www.radiocrestin.ro/radio-doi', body)
        self.assertIn('https://admin.exemplu.test/portal/partners/partnerstation/', body)
        self.assertNotIn('{{', body)

    def test_only_what_was_applied_is_listed(self):
        self.apply({f'{self.doi.pk}:description'})
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject, 'Modificările pentru Radio Doi sunt live')
        self.assertNotIn('Radio Unu FM', mail.outbox[0].body)

    def test_applying_nothing_sends_nothing(self):
        with patch(QUEUE) as queued:
            self.apply(set())
        queued.assert_not_called()
        self.assertEqual(mail.outbox, [])
        self.assertFalse(changes_live.queue(self.agreement, []))

    def test_the_email_waits_for_the_commit(self):
        with patch(QUEUE) as queued:
            with self.captureOnCommitCallbacks(execute=False) as callbacks:
                agreement_changes.apply(self.answer(), self.keys(), None)
            queued.assert_not_called()
            for callback in callbacks:
                callback()
        queued.assert_called_once()
        self.assertEqual(queued.call_args.args[0], self.agreement.pk)

    def test_a_failed_send_never_undoes_the_apply(self):
        with patch('django.core.mail.EmailMessage.send', side_effect=OSError('SMTP down')):
            applied = self.apply({f'{self.unu.pk}:name'})
        self.assertEqual(applied, [f'{self.unu.pk}:name'])
        self.assertEqual(Stations.objects.get(pk=self.unu.pk).title, 'Radio Unu FM')
        self.assertFalse(Stations.objects.get(pk=self.unu.pk).owner.agreement.to_review)
        # Queuing itself failing (the broker down) doesn't either.
        self.send_changes(self.doi, description='Altă descriere.')
        with patch(QUEUE, side_effect=ConnectionError('broker down')):
            self.apply({f'{self.doi.pk}:description'})
        self.assertEqual(Stations.objects.get(pk=self.doi.pk).description, 'Altă descriere.')

    def test_no_login_past_its_first_steps_no_email(self):
        account = self.agreement.partner_account
        account.onboarded_at = None
        account.save(update_fields=['onboarded_at'])
        self.apply(self.keys())
        self.assertEqual(mail.outbox, [])
