from unittest.mock import patch
from urllib.parse import urlsplit

from allauth.account.models import EmailAddress

from django.contrib.auth import get_user_model
from django.core import mail
from django.urls import reverse

from superapp.apps.radio_crestin.models import AgreementStatus
from superapp.apps.radio_crestin.services import agreement_terms, agreements

from ..models import PartnerAccount
from .helpers import PASSWORD, PortalTestCase, producer_agreement, sign_up, station_agreement


def access(code: str) -> str:
    return reverse('admin:partners_access', args=(code,))


class AccessLinkTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        self.agreement = station_agreement('radio-exemplu', 'radio-exemplu-kids')

    def set_password(self, code=None, password=PASSWORD, again=None, email=''):
        code = code or self.agreement.code
        return self.client.post(access(code), sign_up(code, email, password, again or ''))

    def test_the_sign_up_starts_with_the_address_we_wrote_to(self):
        page = self.client.get(access(self.agreement.code)).content.decode()
        self.assertIn('name="email"', page)
        self.assertIn('value="radio@exemplu.test"', page)

    def test_a_partner_signs_up_with_its_own_address_and_our_emails_follow_it(self):
        response = self.set_password(email=' Eu@Altul.test ')
        self.assertRedirects(response, reverse('admin:index'), fetch_redirect_response=False)
        user = PartnerAccount.objects.get(agreement=self.agreement).user
        self.assertEqual(user.email, 'eu@altul.test')
        self.assertIsNotNone(user.email_verified)
        self.assertEqual(list(EmailAddress.objects.filter(user=user).values_list('email', 'verified')),
                         [('eu@altul.test', True)])
        self.agreement.owner.refresh_from_db()
        self.assertEqual(self.agreement.owner.email, 'eu@altul.test')
        self.client.logout()
        self.assertTrue(self.client.login(email='eu@altul.test', password=PASSWORD))

    def test_an_address_another_account_has_is_refused_and_nothing_changes(self):
        get_user_model().objects.create_user(email='luat@exemplu.test', password='x')
        response = self.set_password(email='luat@exemplu.test')
        self.assertContains(response, 'already has an account')
        user = PartnerAccount.objects.get(agreement=self.agreement).user
        self.assertEqual((user.email, user.has_usable_password()), ('radio@exemplu.test', False))
        self.agreement.owner.refresh_from_db()
        self.assertEqual(self.agreement.owner.email, 'radio@exemplu.test')

    def test_the_mailed_link_is_the_admins_access_page(self):
        with self.settings(PARTNER_PORTAL_URL='https://admin.exemplu.test'):
            self.assertEqual(agreement_terms.page_url(self.agreement),
                             f'https://admin.exemplu.test/portal/acces/{self.agreement.code}/')
        self.assertEqual(access(self.agreement.code), f'/portal/acces/{self.agreement.code}/')

    def test_the_old_link_opens_the_same_page_in_the_admin(self):
        response = self.client.get(f'/parteneri/acces/{self.agreement.code}/')
        self.assertRedirects(response, access(self.agreement.code), fetch_redirect_response=False)
        self.assertEqual(response['Referrer-Policy'], 'same-origin')
        self.assertIn('no-store', response['Cache-Control'])

    def test_the_page_is_an_account_page_with_the_sites_logo(self):
        page = self.client.get(access(self.agreement.code)).content.decode()
        self.assertIn('class="el-auth-card"', page)
        self.assertIn('el-auth-logo', page)  # radiocrestin.ro's mark, as on the admin's sign-in
        self.assertIn('class="el-auth-form"', page)
        # A sign-up form: the address we wrote to, in a box the partner may change, a password manager's username.
        self.assertIn('name="email"', page)
        self.assertRegex(page, r'<input type="email" name="email" value="radio@exemplu.test"[^>]*autocomplete="username"')

    def test_a_new_partner_sets_a_password_and_is_signed_in(self):
        page = self.client.get(access(self.agreement.code))
        self.assertContains(page, 'Create your account')
        self.assertContains(page, 'radio@exemplu.test')
        self.assertEqual(page['Referrer-Policy'], 'same-origin')
        self.assertIn('no-store', page['Cache-Control'])
        self.agreement.refresh_from_db()
        self.assertEqual(self.agreement.status, AgreementStatus.OPENED)

        response = self.set_password()
        self.assertRedirects(response, reverse('admin:index'), fetch_redirect_response=False)
        user = get_user_model().objects.get(email='radio@exemplu.test')
        # Partners sign in to the admin: staff, in the "Parteneri" group, kept on their pages by the guard.
        self.assertTrue(user.is_staff)
        self.assertEqual(list(user.groups.values_list('name', flat=True)), ['Parteneri'])
        self.assertFalse(user.is_superuser)
        self.assertIsNotNone(user.email_verified)
        self.assertTrue(user.check_password(PASSWORD))
        self.assertEqual(user.partner_account.agreement, self.agreement)
        self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)
        # The first step after the password is the terms.
        self.assertRedirects(self.client.get(reverse('admin:index')), reverse('admin:partners_start_owner'))

    def test_weak_or_different_passwords_are_refused(self):
        response = self.set_password(password='parola')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'el-err')  # Django's validators, under the field
        response = self.set_password(again='Altceva-lung-99')
        user = PartnerAccount.objects.get(agreement=self.agreement).user
        self.assertFalse(user.has_usable_password())  # still invited
        self.assertFalse(user.is_active)

    def test_once_the_account_exists_the_link_only_opens_the_sign_in_page(self):
        self.set_password()
        self.client.logout()
        response = self.client.get(access(self.agreement.code))
        self.assertRedirects(response, reverse('account_login') + '?next=/portal/', fetch_redirect_response=False)

    def test_a_forwarded_link_cannot_take_the_account_over(self):
        self.set_password()
        self.client.logout()
        response = self.set_password(password='Parola-hotului-77')
        self.assertRedirects(response, reverse('account_login') + '?next=/portal/', fetch_redirect_response=False)
        self.assertNotIn('_auth_user_id', self.client.session)
        user = get_user_model().objects.get(email='radio@exemplu.test')
        self.assertTrue(user.check_password(PASSWORD))
        self.assertEqual(PartnerAccount.objects.count(), 1)

    def test_a_new_link_retires_the_old_one(self):
        old = self.agreement.code
        agreements.regenerate_code(self.agreement)
        self.assertEqual(self.client.get(access(old)).status_code, 404)
        self.assertEqual(self.client.get(access(self.agreement.code)).status_code, 200)

    def test_unknown_codes_are_rate_limited_per_ip(self):
        for attempt in range(20):
            self.assertEqual(self.client.get(access(f'necunoscut{attempt:02d}')).status_code, 404)
        self.assertEqual(self.client.get(access(self.agreement.code)).status_code, 429)

    def test_an_address_of_another_account_makes_no_account(self):
        get_user_model().objects.create_user('altul@exemplu.test', 'Ceva-staff-55')
        other = station_agreement('radio-altul', email='altul@exemplu.test')
        self.assertFalse(PartnerAccount.objects.filter(agreement=other).exists())
        response = self.client.get(access(other.code))
        self.assertContains(response, 'This email address is already in use')
        self.set_password(code=other.code)
        self.assertFalse(PartnerAccount.objects.filter(agreement=other).exists())

    def test_a_producer_signs_up_with_its_send_to_address(self):
        producer = producer_agreement()
        self.set_password(code=producer.code)
        self.assertEqual(PartnerAccount.objects.get(agreement=producer).user.email, 'producator@exemplu.test')

    def test_the_request_email_shows_the_stations_address_with_the_code_behind_it(self):
        from superapp.apps.radio_crestin.services import agreement_emails

        agreement_emails.send_request(self.agreement)
        message = mail.outbox[0]
        shown = f'{agreement_terms.site_url()}/radio-exemplu/actualizare-date'
        behind = f'{shown}/{self.agreement.code}/'
        self.assertEqual(message.subject, 'Actualizare stații radio')
        self.assertIn('vă crea un cont', message.body)
        self.assertIn(behind, message.body)  # plain text can't hide it
        self.assertNotIn(':\n\n', message.body)  # a line ending in ":" leads straight into what it announces
        html, kind = message.alternatives[0]
        self.assertEqual(kind, 'text/html')
        self.assertIn(f'<a href="{behind}">{shown}</a>', html)
        self.assertIn('<br>\n- Radio Exemplu Kids', html)  # plain lines, as the text reads: no <ul> to indent
        self.assertNotIn('<ul', html)


class SignInTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        self.agreement = station_agreement('radio-exemplu')
        self.user = self.account(self.agreement).user

    def sign_in(self, password=PASSWORD):
        return self.client.post(reverse('account_login') + '?next=/portal/',
                                {'login': 'radio@exemplu.test', 'password': password})

    def test_a_partner_signs_in_to_the_admin_and_lands_on_its_first_step(self):
        response = self.sign_in()
        self.assertRedirects(response, reverse('admin:index'), fetch_redirect_response=False)
        self.assertRedirects(self.client.get(reverse('admin:index')), reverse('admin:partners_start_owner'))

    def test_after_signing_in_a_partner_lands_on_home_unless_sent_to_one_of_its_own_pages(self):
        # The user: "after login go to homepage". A list, a staff page or nothing: Home.
        self.onboard_account()
        station = self.agreement.owner.stations.get()
        home = reverse('admin:index')
        for wanted in ('', reverse('admin:partners_partnerstation_changelist'),
                       reverse('admin:radio_crestin_stations_changelist'), '/portal/nicaieri/', 'https://exemplu.test/'):
            with self.subTest(wanted=wanted):
                self.client.logout()
                response = self.client.post(reverse('account_login') + (f'?next={wanted}' if wanted else ''),
                                            {'login': 'radio@exemplu.test', 'password': PASSWORD})
                self.assertRedirects(response, home, fetch_redirect_response=False)
        # One of its own pages, say a link in an email: there.
        for wanted in (reverse('admin:partners_partnerstation_change', args=(station.pk,)),
                       reverse('admin:partners_account')):
            with self.subTest(wanted=wanted):
                self.client.logout()
                response = self.client.post(reverse('account_login') + f'?next={wanted}',
                                            {'login': 'radio@exemplu.test', 'password': PASSWORD})
                self.assertRedirects(response, wanted, fetch_redirect_response=False)

    def test_staff_still_go_where_next_says(self):
        staff = get_user_model().objects.create_user('echipa@exemplu.test', PASSWORD)
        staff.is_staff = staff.is_superuser = True
        staff.save()
        EmailAddress.objects.create(user=staff, email=staff.email, verified=True, primary=True)
        wanted = reverse('admin:radio_crestin_stations_changelist')
        response = self.client.post(reverse('account_login') + f'?next={wanted}',
                                    {'login': 'echipa@exemplu.test', 'password': PASSWORD})
        self.assertRedirects(response, wanted, fetch_redirect_response=False)

    def onboard_account(self):
        self.client.force_login(self.user)
        with patch('superapp.apps.partners.services.answers.send_agreement_answer_emails.delay'):
            self.name_owner()
            self.name_representative()
            self.accept_terms()

    def test_a_wrong_password_is_refused_and_counts_toward_the_lockout(self):
        from superapp.apps.authentication.models import SignInLockout

        response = self.sign_in('gresit')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertTrue(SignInLockout.objects.exists())

    def test_partners_reach_only_their_part_of_the_admin(self):
        self.client.force_login(self.user)
        self.assertRedirects(self.client.get('/portal/'), reverse('admin:partners_start_owner'))
        self.assertEqual(self.client.get(reverse('admin:radio_crestin_stations_changelist')).status_code, 403)

    def test_the_old_portal_addresses_go_to_the_admin(self):
        for path in ('/parteneri/', '/parteneri/statii/3/', '/parteneri/autentificare/', '/parteneri/acces/'):
            self.assertRedirects(self.client.get(path), reverse('admin:index'), fetch_redirect_response=False)

    def test_signing_out(self):
        self.client.force_login(self.user)
        self.client.post(reverse('admin:logout'))
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_a_forgotten_password_mails_the_partners_romanian_email(self):
        response = self.client.post(reverse('account_reset_password'), {'email': 'radio@exemplu.test'})
        self.assertEqual(response.status_code, 302)
        message = mail.outbox[-1]
        self.assertIn('parolă nouă', message.subject.lower())
        link = next(line for line in message.body.splitlines() if '/accounts/password/reset/key/' in line).strip()
        # The key moves out of the address, then the new password is set.
        form = self.client.get(urlsplit(link).path)
        self.assertEqual(form.status_code, 302)
        done = self.client.post(form['Location'], {'password1': 'Parola-noua-2027', 'password2': 'Parola-noua-2027'})
        self.assertEqual(done.status_code, 302)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('Parola-noua-2027'))


class InvitedLoginTests(PortalTestCase):
    """The user: "create users for the owners which are invited", "so the station owner will be a link to a user".
    The login is made with the agreement (services/accounts.py invite); the link sets its password."""

    def setUp(self):
        super().setUp()
        self.agreement = station_agreement('radio-exemplu')

    def login(self, agreement=None):
        return PartnerAccount.objects.select_related('user').get(agreement=agreement or self.agreement).user

    def test_the_agreement_comes_with_an_inactive_login_without_a_password(self):
        user = self.login()
        self.assertEqual(user.email, 'radio@exemplu.test')
        self.assertFalse(user.is_active)
        self.assertFalse(user.has_usable_password())
        self.assertEqual(list(user.groups.values_list('name', flat=True)), ['Parteneri'])
        self.assertFalse(EmailAddress.objects.get(user=user).verified)
        # Not a partner yet: it can't sign in, and its address isn't verified until the link is used.
        self.assertFalse(self.client.login(email='radio@exemplu.test', password=''))

    def test_the_link_sets_its_password_and_activates_the_same_login(self):
        invited = self.login()
        response = self.client.post(access(self.agreement.code), sign_up(self.agreement.code))
        self.assertRedirects(response, reverse('admin:index'), fetch_redirect_response=False)
        user = self.login()
        self.assertEqual(user.pk, invited.pk)
        self.assertTrue(user.is_active)
        self.assertTrue(user.check_password(PASSWORD))
        self.assertIsNotNone(user.email_verified)
        self.assertTrue(EmailAddress.objects.get(user=user).verified)

    def test_inviting_again_reuses_the_login_and_follows_a_new_address(self):
        from superapp.apps.radio_crestin.services import agreement_emails

        invited = self.login()
        agreements.address_to([self.agreement], 'nou@exemplu.test')
        agreement_emails.send_request(self.agreement)
        user = self.login()
        self.assertEqual((user.pk, user.email), (invited.pk, 'nou@exemplu.test'))
        self.assertEqual(list(EmailAddress.objects.filter(user=user).values_list('email', flat=True)),
                         ['nou@exemplu.test'])
        self.assertEqual(PartnerAccount.objects.filter(agreement=self.agreement).count(), 1)
        # Its owner's address changed on its page: the same.
        owner = self.agreement.owner
        owner.email = 'altul@exemplu.test'
        owner.save()
        self.assertEqual(self.login().email, 'altul@exemplu.test')

    def test_a_login_in_use_keeps_its_address(self):
        self.account(self.agreement)
        agreements.address_to([self.agreement], 'nou@exemplu.test')
        agreements.mark_sent(self.agreement)
        self.assertEqual(self.login().email, 'radio@exemplu.test')

    def test_a_partner_that_deleted_its_account_gets_a_login_again_only_when_invited_again(self):
        from ..services import evidence, leaving

        account = self.account(self.agreement)
        leaving.delete_account(account, evidence.Evidence())
        self.assertFalse(PartnerAccount.objects.filter(agreement=self.agreement).exists())
        self.agreement.refresh_from_db()
        self.agreement.save()  # any save: no new login
        self.assertFalse(PartnerAccount.objects.filter(agreement=self.agreement).exists())
        agreements.mark_sent(self.agreement)  # the team invites it again
        self.assertFalse(self.login().has_usable_password())

    def test_existing_agreements_get_their_logins_from_the_migration(self):
        from importlib import import_module

        from django.apps import apps

        migration = import_module('superapp.apps.partners.migrations.0011_logins_for_invited_partners')
        get_user_model().objects.filter(partner_account__agreement=self.agreement).delete()
        producer = producer_agreement()
        get_user_model().objects.filter(partner_account__agreement=producer).delete()
        migration.make_logins(apps, None)
        self.assertFalse(self.login().has_usable_password())
        self.assertEqual(self.login(producer).email, 'producator@exemplu.test')
        self.assertFalse(self.login(producer).is_active)

