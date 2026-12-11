from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.urls import reverse
from django.utils import timezone

from superapp.apps.admin_portal.notifications.models import Notification
from superapp.apps.radio_crestin.models import AgreementAnswer, AgreementStatus, Decision, StationOwner
from superapp.apps.tasks.celery_entrypoint import celery_app

from ..models import PartnerAccount, TermsDecision, TermsDecisionKind, TermsDecisionMethod, TermsVersion
from ..services import terms
from ..tasks import terms as tasks
from .helpers import PASSWORD, PortalTestCase, first_version, station_agreement

EMAILS = 'superapp.apps.partners.services.answers.send_agreement_answer_emails.delay'
TERMS_EMAIL = 'superapp.apps.partners.tasks.terms.send_terms_email.delay'


def new_version(kind='station') -> TermsVersion:
    first = first_version(kind)
    return TermsVersion.objects.create(
        kind=kind, version='2027-03-01', title='Termenii pentru stații, martie 2027',
        url='https://www.exemplu.test/termeni-statii/', summary='Am adăugat podcasturile.',
        consents=[{**item, 'ro': item['ro'].replace('Termenii', 'noii Termeni')} for item in first.consents])


def run_sync(delay):
    """Runs the queued emails now, as the worker would."""
    for call in delay.call_args_list:
        tasks.send_terms_email(*call.args, **call.kwargs)


REJECTION_EMAILS = 'superapp.apps.partners.views.terms.send_rejection_emails.delay'


class TermsTestCase(PortalTestCase):
    def setUp(self):
        super().setUp()
        with patch(EMAILS):
            self.account = self.onboard(station_agreement('radio-exemplu', 'radio-exemplu-kids'))
        self.client.logout()
        mail.outbox.clear()
        self.version = new_version()

    def publish(self):
        concerned = terms.publish(self.version)
        with patch(TERMS_EMAIL) as delay:
            tasks.queue_published(self.version, concerned)
        run_sync(delay)
        return concerned


class PublishingTests(TermsTestCase):
    def test_publishing_emails_who_accepted_an_earlier_version(self):
        never_accepted = station_agreement('radio-tacut', email='tacut@exemplu.test')
        concerned = self.publish()
        self.assertEqual(concerned, [self.agreement.pk])
        self.assertNotIn(never_accepted.pk, concerned)
        self.version.refresh_from_db()
        self.assertEqual(self.version.effective_at - self.version.published_at, timedelta(days=30))
        self.assertIsNotNone(self.version.notified_at)
        message = mail.outbox[-1]
        self.assertEqual(message.to, ['radio@exemplu.test'])
        self.assertIn('Am adăugat podcasturile.', message.body)
        self.assertIn('https://admin.exemplu.test/portal/partener/termeni/', message.body)
        with self.assertRaises(terms.AlreadyPublished):
            terms.publish(self.version)

    def test_the_reminder_seven_days_before_then_the_tacit_acceptance(self):
        self.publish()
        published = self.version.published_at
        mail.outbox.clear()
        with patch(TERMS_EMAIL) as delay:
            self.assertEqual(terms.due_reminders(published + timedelta(days=22)), [])
            reminders = terms.due_reminders(published + timedelta(days=23, hours=1))
        self.assertEqual([ids for _version, ids in reminders], [[self.agreement.pk]])
        tasks.send_terms_email(tasks.REMINDER, version_id=self.version.pk, agreement_id=self.agreement.pk)
        self.assertIn('Reamintire', mail.outbox[-1].subject)
        self.assertEqual(terms.due_reminders(published + timedelta(days=24)), [])  # once

        self.assertEqual(terms.accept_tacitly(published + timedelta(days=29)), [])
        with patch('django.utils.timezone.now', return_value=published + timedelta(days=30, minutes=1)):
            with patch(TERMS_EMAIL) as delay:
                result = tasks.run_terms_schedule()
        self.assertEqual(result, {'reminders': 0, 'tacit': 1})
        decision = TermsDecision.objects.get(terms_version=self.version)
        self.assertEqual((decision.decision, decision.method, decision.email),
                         (TermsDecisionKind.ACCEPT, TermsDecisionMethod.TACIT, 'radio@exemplu.test'))
        run_sync(delay)
        self.assertIn('se aplică de azi', mail.outbox[-1].subject)
        self.assertEqual(terms.accept_tacitly(published + timedelta(days=31)), [])  # once
        self.assertIsNone(terms.pending(self.agreement))

    def test_the_tasks_can_be_sent_by_the_beat(self):
        celery_app.loader.import_default_modules()
        for name in ('superapp.apps.partners.tasks.terms.run_terms_schedule',
                     'superapp.apps.partners.tasks.terms.send_terms_email',
                     'superapp.apps.partners.tasks.terms.send_rejection_emails'):
            task = celery_app.tasks[name]
            self.assertEqual(task.soft_time_limit, task.time_limit)


class DecidingTests(TermsTestCase):
    def setUp(self):
        super().setUp()
        self.publish()
        self.client.force_login(self.account.user)

    def test_a_banner_on_every_page_until_the_partner_decides(self):
        for name in ('admin:index', 'admin:partners_partnerstation_changelist', 'admin:partners_account',
                     'admin:partners_contacts'):
            self.assertContains(self.client.get(reverse(name)), 'Am adăugat podcasturile.')
        page = self.client.get(reverse('admin:partners_terms'))
        self.assertContains(page, 'I accept the new terms')

    def test_accepting_explicitly(self):
        response = self.client.post(reverse('admin:partners_terms'), {'consent_rights': 'on', 'consent_terms': 'on'})
        self.assertRedirects(response, reverse('admin:partners_terms'), fetch_redirect_response=False)
        decision = TermsDecision.objects.get(terms_version=self.version)
        self.assertEqual(decision.method, TermsDecisionMethod.EXPLICIT)
        self.assertIn('noii Termeni', decision.consents[1]['text'])
        self.assertNotContains(self.client.get(reverse('admin:partners_partnerstation_changelist')),
                               'Am adăugat podcasturile.')
        # It is no longer anyone's to remind or accept tacitly.
        self.assertEqual(terms.accept_tacitly(self.version.effective_at + timedelta(days=1)), [])
        # Later answers carry the version accepted.
        with patch(EMAILS):
            self.client.post(reverse('admin:partners_contacts'), {'public_email': 'radio@exemplu.test'})
        self.agreement.refresh_from_db()
        self.assertEqual(self.agreement.latest_answer.terms_version, '2027-03-01')

    def test_rejecting_disables_the_stations_and_deletes_the_login_but_keeps_the_evidence(self):
        staff = get_user_model().objects.create_user('staff@exemplu.test', 'Staff-parola-55')
        staff.is_staff = staff.is_superuser = True
        staff.save()
        page = self.client.get(reverse('admin:partners_terms_reject'))
        self.assertContains(page, 'Radio Exemplu Kids')
        self.assertContains(page, 'your account is deleted')
        answers_before = AgreementAnswer.objects.filter(agreement=self.agreement).count()
        with patch(REJECTION_EMAILS) as emails:
            response = self.client.post(reverse('admin:partners_terms_reject'))
        self.assertContains(response, 'We have your answer')
        self.assertNotIn('_auth_user_id', self.client.session)

        self.agreement.refresh_from_db()
        self.assertEqual(self.agreement.status, AgreementStatus.DECLINED)
        self.assertEqual(self.agreement.latest_answer.decision, Decision.DECLINE)
        for station in self.agreement.owner.stations.all():
            self.assertTrue(station.disabled)
            self.assertEqual(station.platforms, [])
        self.assertFalse(PartnerAccount.objects.exists())
        self.assertFalse(get_user_model().objects.filter(email='radio@exemplu.test').exists())
        self.assertTrue(StationOwner.objects.filter(pk=self.agreement.owner_id).exists())
        self.assertEqual(AgreementAnswer.objects.filter(agreement=self.agreement).count(), answers_before + 1)
        rejected = TermsDecision.objects.get(decision=TermsDecisionKind.REJECT)
        self.assertEqual((rejected.terms_version, rejected.email), (self.version, 'radio@exemplu.test'))
        self.assertEqual(TermsDecision.objects.filter(agreement=self.agreement).count(), 2)
        self.assertTrue(Notification.objects.filter(recipient=staff).exists())

        decision_id, email, titles = emails.call_args.args
        tasks.send_rejection_emails(decision_id, email, titles)
        self.assertIn('Radio Exemplu Kids', mail.outbox[-1].body)
        # The version concerns it no more.
        self.assertFalse(terms.eligible(self.version).exists())

    def reject(self):
        self.client.force_login(self.account.user)
        with patch(REJECTION_EMAILS):
            self.client.post(reverse('admin:partners_terms_reject'))

    def set_password(self, code):
        return self.client.post(reverse('admin:partners_access', args=(code,)),
                                {'new_password1': PASSWORD, 'new_password2': PASSWORD})

    def test_rejecting_kills_every_link_mailed_so_far(self):
        old_code = self.agreement.code
        self.reject()
        self.agreement.refresh_from_db()
        self.assertNotEqual(self.agreement.code, old_code)
        self.assertEqual(self.client.get(reverse('admin:partners_access', args=(old_code,))).status_code, 404)
        self.set_password(old_code)
        self.assertFalse(PartnerAccount.objects.exists())

    def test_after_rejecting_not_even_the_new_link_makes_a_login_until_the_team_invites_again(self):
        self.reject()
        self.agreement.refresh_from_db()
        code = self.agreement.code
        self.assertContains(self.client.get(reverse('admin:partners_access', args=(code,))), 'You rejected the terms')
        self.assertContains(self.set_password(code), 'You rejected the terms')
        self.assertFalse(PartnerAccount.objects.exists())

        # The team sends the request email again: its new link makes the login, then the terms come first.
        from superapp.apps.radio_crestin.services import agreement_emails
        with patch('django.utils.timezone.now', return_value=timezone.now() + timedelta(seconds=1)):
            self.assertTrue(agreement_emails.send_request(self.agreement))
        self.assertIn(f'/portal/acces/{code}/', mail.outbox[-1].body)
        self.assertRedirects(self.set_password(code), reverse('admin:index'), fetch_redirect_response=False)
        self.assertTrue(PartnerAccount.objects.filter(agreement=self.agreement).exists())
        self.assertRedirects(self.client.get(reverse('admin:index')), reverse('admin:partners_start_owner'))
