from django.contrib.auth import get_user_model
from django.core import mail
from django.urls import reverse

from superapp.apps.radio_crestin.models import AgreementStatus
from superapp.apps.radio_crestin.services import agreement_terms, agreements

from ..models import PartnerAccount
from .helpers import PASSWORD, PortalTestCase, producer_agreement, station_agreement


def access(code: str) -> str:
    return reverse('partners:access', args=(code,))


class AccessLinkTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        self.agreement = station_agreement('radio-exemplu', 'radio-exemplu-kids')

    def set_password(self, code=None, password=PASSWORD, again=None):
        return self.client.post(access(code or self.agreement.code),
                                {'new_password1': password, 'new_password2': again or password})

    def test_the_mailed_link_is_the_portal_access_page(self):
        with self.settings(PARTNER_PORTAL_URL='https://admin.exemplu.test'):
            self.assertEqual(agreement_terms.page_url(self.agreement),
                             f'https://admin.exemplu.test/parteneri/acces/{self.agreement.code}/')

    def test_a_new_partner_sets_a_password_and_is_signed_in(self):
        page = self.client.get(access(self.agreement.code))
        self.assertContains(page, 'Setați parola')
        self.assertContains(page, 'radio@exemplu.test')
        self.assertEqual(page['Referrer-Policy'], 'same-origin')
        self.assertIn('no-store', page['Cache-Control'])
        self.agreement.refresh_from_db()
        self.assertEqual(self.agreement.status, AgreementStatus.OPENED)

        response = self.set_password()
        self.assertRedirects(response, reverse('partners:home'), fetch_redirect_response=False)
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
        self.assertRedirects(self.client.get(reverse('partners:home')), reverse('partners:onboarding_terms'))

    def test_weak_or_different_passwords_are_refused_in_romanian(self):
        response = self.set_password(password='parola')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(PartnerAccount.objects.exists())
        self.assertContains(response, 'parol')  # Django's validators, in Romanian
        response = self.set_password(again='Altceva-lung-99')
        self.assertFalse(PartnerAccount.objects.exists())

    def test_once_the_account_exists_the_link_only_opens_the_sign_in_page(self):
        self.set_password()
        self.client.logout()
        response = self.client.get(access(self.agreement.code))
        self.assertRedirects(response, reverse('partners:login'), fetch_redirect_response=False)
        login = self.client.get(reverse('partners:login'))
        self.assertContains(login, 'value="radio@exemplu.test"')

    def test_a_forwarded_link_cannot_take_the_account_over(self):
        self.set_password()
        self.client.logout()
        response = self.set_password(password='Parola-hotului-77')
        self.assertRedirects(response, reverse('partners:login'), fetch_redirect_response=False)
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
        get_user_model().objects.create_user('radio@exemplu.test', 'Ceva-staff-55')
        response = self.client.get(access(self.agreement.code))
        self.assertContains(response, 'Adresa are deja un cont')
        self.set_password()
        self.assertFalse(PartnerAccount.objects.exists())

    def test_a_producer_signs_up_with_its_send_to_address(self):
        producer = producer_agreement()
        self.set_password(code=producer.code)
        self.assertEqual(PartnerAccount.objects.get().user.email, 'producator@exemplu.test')

    def test_the_request_email_links_to_the_portal_and_mentions_the_password(self):
        from superapp.apps.radio_crestin.services import agreement_emails

        agreement_emails.send_request(self.agreement)
        body = mail.outbox[0].body
        self.assertIn(f'/parteneri/acces/{self.agreement.code}/', body)
        self.assertIn('parol', body)


class SignInTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        self.agreement = station_agreement('radio-exemplu')
        self.user = self.account(self.agreement).user

    def test_a_partner_signs_in_and_lands_in_the_portal(self):
        response = self.client.post(reverse('partners:login'), {'login': 'radio@exemplu.test', 'password': PASSWORD})
        self.assertRedirects(response, reverse('partners:home'), fetch_redirect_response=False)

    def test_a_wrong_password_is_refused_and_counts_toward_the_lockout(self):
        from superapp.apps.authentication.models import SignInLockout

        response = self.client.post(reverse('partners:login'), {'login': 'radio@exemplu.test', 'password': 'gresit'})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertTrue(SignInLockout.objects.exists())

    def test_staff_signing_in_there_go_to_the_admin(self):
        staff = get_user_model().objects.create_user('staff@exemplu.test', 'Staff-parola-55')
        staff.is_staff = True
        staff.save()
        response = self.client.post(reverse('partners:login'), {'login': 'staff@exemplu.test',
                                                                'password': 'Staff-parola-55'})
        self.assertEqual(response.status_code, 302)
        self.assertNotIn('/parteneri/', response['Location'])

    def test_partners_reach_only_their_part_of_the_admin(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get('/portal/').status_code, 200)
        self.assertEqual(self.client.get(reverse('admin:radio_crestin_stations_changelist')).status_code, 403)

    def test_signing_out(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse('partners:logout'))
        self.assertRedirects(response, reverse('partners:login'), fetch_redirect_response=False)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_a_forgotten_password_mails_a_romanian_link_to_the_portal(self):
        response = self.client.post(reverse('partners:password_reset'), {'email': 'radio@exemplu.test'})
        self.assertRedirects(response, reverse('partners:password_reset_done'), fetch_redirect_response=False)
        message = mail.outbox[-1]
        self.assertIn('parolă nouă', message.subject.lower())
        link = next(line for line in message.body.splitlines() if '/parteneri/parola-noua/' in line).strip()
        path = link.removeprefix('https://admin.exemplu.test')
        # The key moves out of the address, then the new password signs the partner in.
        form = self.client.get(path)
        self.assertEqual(form.status_code, 302)
        page = self.client.get(form['Location'])
        self.assertContains(page, 'Alegeți parola nouă')
        done = self.client.post(form['Location'], {'password1': 'Parola-noua-2027', 'password2': 'Parola-noua-2027'})
        self.assertEqual(done.status_code, 302)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('Parola-noua-2027'))
