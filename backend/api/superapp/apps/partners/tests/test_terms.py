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
from ..services import emails as partner_emails, terms
from ..tasks import terms as tasks
from .helpers import PASSWORD, PortalTestCase, first_version, producer_agreement, sign_up, station_agreement

EMAILS = 'superapp.apps.partners.services.answers.send_agreement_answer_emails.delay'
TERMS_EMAIL = 'superapp.apps.partners.tasks.terms.send_terms_email.delay'


def new_version(kind='station', version='2027-03-01', **values) -> TermsVersion:
    first = first_version(kind)
    return TermsVersion.objects.create(
        kind=kind, version=version, title='Termenii pentru stații, martie 2027',
        url='https://www.exemplu.test/termeni-statii/', summary=values.get('summary', 'Am adăugat podcasturile.'),
        consents=[{**item, 'ro': item['ro'].replace('Termenii', 'noii Termeni')} for item in first.consents])


def run_sync(delay):
    """Runs the queued emails now, as the worker would."""
    for call in delay.call_args_list:
        tasks.send_terms_email(*call.args, **call.kwargs)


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
                     'superapp.apps.partners.tasks.terms.send_leaving_emails'):
            task = celery_app.tasks[name]
            self.assertEqual(task.soft_time_limit, task.time_limit)


class PublishingQuietlyTests(TermsTestCase):
    """The user: "publish, but not notify anyone". New partners accept it; the others stay on what they accepted."""

    def later(self, **delta):
        return patch('django.utils.timezone.now', return_value=timezone.now() + timedelta(**delta))

    def run_schedule(self):
        with patch(TERMS_EMAIL) as delay:
            result = tasks.run_terms_schedule()
        run_sync(delay)
        return result

    def onboard_another(self):
        del self.account  # setUp's partner hides the builder of the same name, which onboard() calls
        agreement = station_agreement('radio-nou', email='nou@exemplu.test')
        with patch(EMAILS):
            self.onboard(agreement)
        mail.outbox.clear()
        return agreement

    def test_nobody_is_told_at_publishing_or_later_and_nobody_accepts_it_tacitly(self):
        self.assertEqual(terms.publish(self.version, quiet=True), [])
        self.version.refresh_from_db()
        self.assertTrue(self.version.quiet)
        self.assertIsNone(self.version.notified_at)
        self.assertEqual(self.version.effective_at, self.version.published_at)
        for days in (1, 24, 31):
            with self.later(days=days):
                self.assertEqual(self.run_schedule(), {'reminders': 0, 'tacit': 0})
        # Not even an email asked for by hand.
        tasks.send_terms_email(tasks.PUBLISHED, version_id=self.version.pk, agreement_id=self.agreement.pk)
        self.assertEqual(mail.outbox, [])
        self.assertEqual(terms.latest_decision(self.agreement).terms_version, first_version())
        self.assertIsNone(terms.pending(self.agreement))

    def test_the_partners_pages_say_nothing_of_it(self):
        terms.publish(self.version, quiet=True)
        self.client.force_login(self.account.user)
        for name in ('admin:index', 'admin:partners_partnerstation_changelist', 'admin:partners_account',
                     'admin:partners_terms'):
            page = self.client.get(reverse(name))
            self.assertEqual(page.status_code, 200)
            self.assertNotContains(page, 'Am adăugat podcasturile.')
        self.assertNotContains(page, 'I accept the new terms')

    def test_a_new_partner_accepts_it(self):
        terms.publish(self.version, quiet=True)
        agreement = self.onboard_another()
        self.assertEqual(terms.latest_decision(agreement).terms_version, self.version)

    def test_a_version_still_waiting_keeps_waiting_under_a_quiet_one(self):
        self.publish()
        quiet = new_version(version='2027-03-10', summary='Alte cuvinte.')
        with self.later(days=5):
            terms.publish(quiet, quiet=True)
        with self.later(days=6):
            self.assertEqual(terms.pending(self.agreement), self.version)  # its banner stays
        with self.later(days=24):
            self.assertEqual(self.run_schedule()['reminders'], 1)
        with self.later(days=31):
            self.assertEqual(self.run_schedule()['tacit'], 1)
            self.assertIsNone(terms.pending(self.agreement))
        self.assertEqual(terms.latest_decision(self.agreement).terms_version, self.version)

    def test_a_version_emailed_after_a_quiet_one_concerns_everybody(self):
        terms.publish(self.version, quiet=True)
        first = self.agreement
        newcomer = self.onboard_another()  # on the quiet version
        self.version = emailed = new_version(version='2027-06-01', summary='Am adăugat predicile.')
        self.assertCountEqual(self.publish(), [first.pk, newcomer.pk])
        self.assertCountEqual([to for message in mail.outbox for to in message.to],
                              ['radio@exemplu.test', 'nou@exemplu.test'])
        for agreement in (first, newcomer):
            self.assertEqual(terms.pending(agreement), emailed)

    def test_deleting_the_account_is_recorded_on_the_version_it_accepted(self):
        terms.publish(self.version, quiet=True)
        self.client.force_login(self.account.user)
        with patch(ACCOUNT_DELETED_EMAILS):
            self.client.post(reverse('admin:partners_account_delete'), {'understood': 'on'}, **CONTAINER)
        deleted = TermsDecision.objects.get(agreement=self.agreement, decision=TermsDecisionKind.ACCOUNT_DELETED)
        self.assertEqual(deleted.terms_version, first_version())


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

    def test_the_way_to_leave_is_deleting_the_account_never_rejecting(self):
        # The user: "remove respinge termenii button and add a button to delete the account".
        for name in ('admin:partners_terms', 'admin:partners_account', 'admin:partners_partnerstation_changelist'):
            page = self.client.get(reverse(name))
            self.assertNotContains(page, 'eject')  # no "Reject the terms", "I reject them", "unless you reject them"
            self.assertContains(page, reverse('admin:partners_account_delete'))
        self.assertContains(self.client.get(reverse('admin:partners_terms')), "If you don't agree")


ACCOUNT_DELETED_EMAILS = 'superapp.apps.partners.views.account.send_leaving_emails.delay'
CONTAINER = {'HTTP_X_UI_CONTAINER': 'dialog'}


class DeletingTheAccountTests(TermsTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.account.user)

    def delete_account(self, **headers):
        with patch(ACCOUNT_DELETED_EMAILS) as emails:
            response = self.client.post(reverse('admin:partners_account_delete'), {'understood': 'on'}, **headers)
        return response, emails

    def set_password(self, code):
        return self.client.post(reverse('admin:partners_access', args=(code,)), sign_up(code))

    def test_the_dialog_names_what_happens_and_asks_to_confirm(self):
        dialog = self.client.get(reverse('admin:partners_account_delete'), **CONTAINER)
        self.assertContains(dialog, 'Your 2 stations are disabled and taken off the Radio Creștin website and apps')
        self.assertContains(dialog, 'Radio Exemplu Kids')
        self.assertContains(dialog, 'We keep the answers you signed')
        self.assertContains(dialog, "I understand that this can&#x27;t be undone")
        refused = self.client.post(reverse('admin:partners_account_delete'), {}, **CONTAINER)
        self.assertEqual(refused.status_code, 422)
        self.assertTrue(PartnerAccount.objects.exists())

    def test_deleting_disables_the_stations_and_deletes_the_login_but_keeps_the_evidence(self):
        staff = get_user_model().objects.create_user('staff@exemplu.test', 'Staff-parola-55')
        staff.is_staff = staff.is_superuser = True
        staff.save()
        answers_before = AgreementAnswer.objects.filter(agreement=self.agreement).count()
        response, emails = self.delete_account(**CONTAINER)
        # The dialog sends the browser to the confirmation, signed out (once; then the sign-in).
        self.assertEqual(response['HX-Redirect'], reverse('admin:partners_account_deleted'))
        self.assertNotIn('_auth_user_id', self.client.session)
        done = self.client.get(reverse('admin:partners_account_deleted'))
        self.assertContains(done, 'Your account was deleted')
        self.assertContains(done, 'Radio Exemplu Kids')
        self.assertRedirects(self.client.get(reverse('admin:partners_account_deleted')), reverse('account_login'),
                             fetch_redirect_response=False)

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
        # Its own decision kind, not a rejection of the terms.
        deleted = TermsDecision.objects.get(agreement=self.agreement, decision=TermsDecisionKind.ACCOUNT_DELETED)
        self.assertEqual(deleted.email, 'radio@exemplu.test')
        self.assertFalse(TermsDecision.objects.filter(decision=TermsDecisionKind.REJECT).exists())
        self.assertTrue(Notification.objects.filter(recipient=staff, title__contains='deleted its account').exists())

        decision_id, email, titles = emails.call_args.args
        tasks.send_leaving_emails(decision_id, email, titles)
        self.assertIn('Am șters contul dumneavoastră', mail.outbox[-1].body)
        self.assertIn('Radio Exemplu Kids', mail.outbox[-1].body)
        team = partner_emails.team_account_deleted(self.agreement, deleted.terms_version, email, titles)
        self.assertIn('și-a șters contul', team.subject)

    def test_without_javascript_the_confirmation_is_a_page(self):
        response, _emails = self.delete_account()
        self.assertRedirects(response, reverse('admin:partners_account_deleted'), fetch_redirect_response=False)

    def test_a_pending_version_concerns_it_no_more_and_the_others_still_accept_it_tacitly(self):
        self.publish()
        self.delete_account(**CONTAINER)
        self.assertFalse(terms.eligible(self.version).exists())
        self.assertEqual(TermsDecision.objects.get(decision=TermsDecisionKind.ACCOUNT_DELETED).terms_version,
                         self.version)
        self.assertEqual(terms.accept_tacitly(self.version.effective_at + timedelta(days=1)), [])

    def test_deleting_kills_every_link_mailed_so_far(self):
        old_code = self.agreement.code
        self.delete_account(**CONTAINER)
        self.agreement.refresh_from_db()
        self.assertNotEqual(self.agreement.code, old_code)
        self.assertEqual(self.client.get(reverse('admin:partners_access', args=(old_code,))).status_code, 404)
        self.set_password(old_code)
        self.assertFalse(PartnerAccount.objects.exists())

    def test_after_deleting_not_even_the_new_link_makes_a_login_until_the_team_invites_again(self):
        self.delete_account(**CONTAINER)
        self.agreement.refresh_from_db()
        code = self.agreement.code
        self.assertContains(self.client.get(reverse('admin:partners_access', args=(code,))), 'You deleted your account')
        self.assertContains(self.set_password(code), 'You deleted your account')
        self.assertFalse(PartnerAccount.objects.exists())

        # The team sends the request email again: its new link makes the login, then the first steps.
        from superapp.apps.radio_crestin.services import agreement_emails
        with patch('django.utils.timezone.now', return_value=timezone.now() + timedelta(seconds=1)):
            self.assertTrue(agreement_emails.send_request(self.agreement))
        self.assertIn(f'/portal/acces/{code}/', mail.outbox[-1].body)
        self.assertRedirects(self.set_password(code), reverse('admin:index'), fetch_redirect_response=False)
        self.assertTrue(PartnerAccount.objects.filter(agreement=self.agreement).exists())
        self.assertRedirects(self.client.get(reverse('admin:index')), reverse('admin:partners_start_owner'))

    def test_a_rejection_from_before_stays_readable(self):
        # Until 2026-12-11 partners left by rejecting the terms: those decisions keep their kind and words.
        rejected = TermsDecision.objects.create(
            agreement=self.agreement, terms_version=first_version(), decision=TermsDecisionKind.REJECT,
            method=TermsDecisionMethod.EXPLICIT, email='radio@exemplu.test')
        self.assertEqual(rejected.get_decision_display(), 'Rejected')
        self.assertTrue(terms.has_left(self.agreement))
        self.assertEqual(terms.left_since_invited(self.agreement), TermsDecisionKind.REJECT)
        PartnerAccount.objects.all().delete()
        self.client.logout()
        self.assertContains(self.client.get(reverse('admin:partners_access', args=(self.agreement.code,))),
                            'You rejected the terms')
        staff = get_user_model().objects.create_user('staff@exemplu.test', 'Staff-parola-55')
        staff.is_staff = staff.is_superuser = True
        staff.save()
        self.client.force_login(staff)
        listing = self.client.get(reverse('admin:partners_termsdecision_changelist'))
        self.assertContains(listing, 'Rejected')
        self.assertContains(listing, 'Account deleted')  # the view for the new kind


class ProducerDeletingTheAccountTests(PortalTestCase):
    def test_a_producer_deletes_its_account_and_its_songs_leave_the_catalogue(self):
        with patch(EMAILS):
            account = self.onboard(producer_agreement())
        dialog = self.client.get(reverse('admin:partners_account_delete'), **CONTAINER)
        self.assertContains(dialog, 'We no longer include your songs in Radio Creștin.')
        with patch(ACCOUNT_DELETED_EMAILS):
            self.client.post(reverse('admin:partners_account_delete'), {'understood': 'on'}, **CONTAINER)
        agreement = account.agreement
        agreement.refresh_from_db()
        self.assertEqual(agreement.status, AgreementStatus.DECLINED)  # its consent for the catalogue ends
        self.assertFalse(PartnerAccount.objects.exists())
        self.assertContains(self.client.get(reverse('admin:partners_account_deleted')),
                            'We no longer include your songs in Radio Creștin.')


class FirstTermsPagesTests(PortalTestCase):
    """The first terms (2026-12-09) keep their own dated pages: the undated pages carry the next wording."""

    def test_the_first_versions_link_to_their_dated_pages(self):
        urls = dict(TermsVersion.objects.filter(version='2026-12-09').values_list('kind', 'url'))
        self.assertEqual(urls, {
            'station': 'https://www.radiocrestin.ro/termeni-statii/2026-12-09/',
            'producer': 'https://www.radiocrestin.ro/termeni-producatori/2026-12-09/',
        })
