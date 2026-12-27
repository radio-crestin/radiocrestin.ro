"""The staff side: the terms' admin pages, publishing from there, and what an agreement's and an owner's pages say
about the partner's login and terms."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.urls import reverse
from django.utils import timezone

from superapp.apps.radio_crestin.models import ContactMessage, StationOwner

from ..models import PartnerAccount, TermsDecision
from .helpers import PASSWORD, PortalTestCase, station_agreement
from .test_terms import EMAILS, TERMS_EMAIL, new_version, run_sync


class StaffTestCase(PortalTestCase):
    def setUp(self):
        super().setUp()
        with patch(EMAILS):
            self.partner = self.onboard(station_agreement('radio-exemplu', 'radio-exemplu-kids'))
        self.client.logout()
        mail.outbox.clear()
        self.staff = get_user_model().objects.create_superuser(email='echipa@exemplu.test', password='x')
        self.staff.email_verified = timezone.now()
        self.staff.save()
        self.client.force_login(self.staff)

    def get(self, name, *args, query=''):
        response = self.client.get(reverse(name, args=args) + query)
        self.assertEqual(response.status_code, 200, name)
        return response.content.decode()


class TermsAdminTests(StaffTestCase):
    def test_the_terms_pages_render(self):
        version = new_version()
        decision = TermsDecision.objects.get(agreement=self.agreement)
        self.assertIn('Termenii pentru stații', self.get('admin:partners_termsversion_changelist'))
        self.assertIn('Draft', self.get('admin:partners_termsversion_change', version.pk))
        self.get('admin:partners_termsversion_add')
        self.assertIn('Accepted', self.get('admin:partners_termsdecision_changelist'))
        self.get('admin:partners_termsdecision_change', decision.pk)

    def test_decisions_are_read_only(self):
        decision = TermsDecision.objects.get(agreement=self.agreement)
        self.assertEqual(self.client.get(reverse('admin:partners_termsdecision_add')).status_code, 403)
        self.client.post(reverse('admin:partners_termsdecision_change', args=(decision.pk,)), {'email': 'x@y.test'})
        self.client.post(reverse('admin:partners_termsdecision_delete', args=(decision.pk,)), {'post': 'yes'})
        decision.refresh_from_db()
        self.assertEqual(decision.email, 'radio@exemplu.test')

    def test_publishing_asks_first_naming_who_is_emailed_then_emails_them(self):
        version = new_version()
        url = reverse('admin:partners_termsversion_publish', args=(version.pk,))
        page = self.client.get(url).content.decode()
        self.assertIn('Emails 1 partner who accepted an earlier version: Radio Exemplu', page)
        version.refresh_from_db()
        self.assertIsNone(version.published_at)
        with patch(TERMS_EMAIL) as delay:
            self.client.post(url)  # nobody chosen to be told or not: nothing happens
            version.refresh_from_db()
            self.assertIsNone(version.published_at)
            response = self.client.post(url, {'notify': 'email'})
        self.assertEqual(response.status_code, 302)
        run_sync(delay)
        version.refresh_from_db()
        self.assertIsNotNone(version.published_at)
        self.assertEqual(mail.outbox[-1].to, ['radio@exemplu.test'])
        # Published: its words can't change, it can't be published again or deleted.
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.post(reverse('admin:partners_termsversion_change', args=(version.pk,)), {
            'kind': 'station', 'version': 'altă', 'title': 'Alt titlu', 'url': version.url, 'summary': 'x',
            'consents': '[]'})
        version.refresh_from_db()
        self.assertEqual(version.title, 'Termenii pentru stații, martie 2027')
        self.client.post(reverse('admin:partners_termsversion_delete', args=(version.pk,)), {'post': 'yes'})
        self.assertTrue(type(version).objects.filter(pk=version.pk).exists())

    def test_publishing_without_notifying_anyone(self):
        version = new_version()
        url = reverse('admin:partners_termsversion_publish', args=(version.pk,))
        page = self.client.get(url)
        self.assertContains(page, 'Existing partners stay on the version they accepted')
        self.assertEqual(page.context['form']['notify'].value(), 'email')  # the default stays: tell them
        with patch(TERMS_EMAIL) as delay:
            self.assertEqual(self.client.post(url, {'notify': 'quiet'}).status_code, 302)
        delay.assert_not_called()
        version.refresh_from_db()
        self.assertTrue(version.quiet)
        self.assertIsNotNone(version.published_at)
        page = self.get('admin:partners_termsversion_change', version.pk)
        self.assertIn('None: published quietly', page)
        self.assertIn('Published quietly', page)
        self.assertNotIn('Not decided yet', page)
        self.assertEqual(mail.outbox, [])


class PartnerOnStaffPagesTests(StaffTestCase):
    def test_the_agreement_page_shows_the_login_and_the_terms(self):
        page = self.get('admin:radio_crestin_agreement_change', self.agreement.pk)
        self.assertIn('Partner login', page)
        self.assertIn('radio@exemplu.test', page)  # the login; the representative has no email any more
        self.assertIn('Accepted 2026-12-09', page)
        self.assertIn('Terms decisions', page)

    def test_the_owner_page_shows_the_login_the_terms_and_its_stations(self):
        page = self.get('admin:radio_crestin_stationowner_change', self.agreement.owner_id)
        self.assertIn('Partner login', page)
        self.assertIn('Radio Exemplu Kids', page)
        self.assertIn('Done', page)  # the onboarding

    def test_an_invited_owners_login_links_its_user(self):
        # The user: "so the station owner will be a link to a user".
        other = station_agreement('radio-nou', email='nou@exemplu.test')
        user = PartnerAccount.objects.get(agreement=other).user
        user_url = reverse('admin:authentication_user_change', args=(user.pk,))
        for page in (self.get('admin:radio_crestin_agreement_change', other.pk),
                     self.get('admin:radio_crestin_stationowner_change', other.owner_id)):
            self.assertIn(f'href="{user_url}"', page)
            self.assertIn('Not invited yet', page)  # no request email yet
            self.assertIn('Never signed in', page)
        from superapp.apps.radio_crestin.services import agreements

        agreements.mark_sent(other)
        self.assertIn('Invited', self.get('admin:radio_crestin_stationowner_change', other.owner_id))
        # The list: each owner's login, one query for all of them.
        page = self.get('admin:radio_crestin_stationowner_changelist')
        self.assertIn(f'href="{user_url}"', page)
        self.assertIn('>Invited</span>', page)
        self.assertIn('>Active</span>', page)  # this class's partner, signed in
        # The user's page names its owner, a link back.
        page = self.get('admin:authentication_user_change', user.pk)
        self.assertIn(f'href="{reverse("admin:radio_crestin_stationowner_change", args=(other.owner_id,))}"', page)
        self.assertIn('Radio Nou', page)

    def test_an_owner_without_an_address_has_no_login(self):
        owner = StationOwner.objects.create(name='Fără adresă', email='')
        from superapp.apps.radio_crestin.services import agreements

        agreement = agreements.for_owner(owner)
        self.assertFalse(PartnerAccount.objects.filter(agreement=agreement).exists())
        page = self.get('admin:radio_crestin_stationowner_change', owner.pk)
        self.assertIn('No login', page)
        self.assertIn('No address to send its link to', page)

    def test_the_lists_render_with_their_tabs(self):
        page = self.get('admin:radio_crestin_agreement_changelist')
        self.assertIn('Changes to review', page)
        self.get('admin:radio_crestin_agreement_changelist', query='?view=to_review')
        page = self.get('admin:radio_crestin_stationowner_changelist')
        self.assertIn('Waiting for an answer', page)
        self.get('admin:radio_crestin_stationowner_changelist', query='?view=accepted')

    def test_an_owner_who_decided_on_the_terms_cant_be_deleted(self):
        owner = StationOwner.objects.get(pk=self.agreement.owner_id)
        self.client.post(reverse('admin:radio_crestin_stationowner_delete', args=(owner.pk,)), {'post': 'yes'})
        self.assertTrue(StationOwner.objects.filter(pk=owner.pk).exists())

    def test_staff_opening_the_link_see_a_notice_never_the_password_form(self):
        other = station_agreement('radio-nou', email='nou@exemplu.test')
        url = reverse('admin:partners_access', args=(other.code,))
        page = self.client.get(url).content.decode()
        self.assertIn('Staff can’t set a partner’s password', page)
        self.assertNotIn('new_password1', page)
        self.client.post(url, {'new_password1': PASSWORD, 'new_password2': PASSWORD})
        self.assertFalse(PartnerAccount.objects.get(agreement=other).user.has_usable_password())
        other.refresh_from_db()
        self.assertIsNone(other.first_opened_at)

    def test_the_new_station_requests_show_on_the_owners_page(self):
        ContactMessage.objects.create(kind='station', email='ana@exemplu.test', subject='Radio Exemplu Trei',
                                      station_owner_id=self.agreement.owner_id)
        self.assertIn('Radio Exemplu Trei', self.get('admin:radio_crestin_stationowner_change',
                                                     self.agreement.owner_id))
