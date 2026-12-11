from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse

from superapp.apps.radio_crestin.models import (
    AgreementAnswer, AgreementAnswerStation, AgreementStatus, ContactKind, ContactMessage, Decision, OwnerType,
)
from superapp.apps.radio_crestin.services import agreement_changes, agreements as rc

from ..models import TermsDecision, TermsDecisionMethod
from .helpers import ORGANIZATION, PortalTestCase, first_version, make_station, producer_agreement, station_agreement

EMAILS = 'superapp.apps.partners.services.answers.send_agreement_answer_emails.delay'


def png(side=600) -> SimpleUploadedFile:
    from io import BytesIO

    from PIL import Image

    out = BytesIO()
    Image.new('RGB', (side, side), (200, 30, 30)).save(out, format='PNG')
    return SimpleUploadedFile('sigla.png', out.getvalue(), content_type='image/png')


class OnboardingTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        self.agreement = station_agreement('radio-exemplu', 'radio-exemplu-kids')
        self.account = self.sign_in(self.agreement)

    def test_the_steps_go_in_order_and_cannot_be_skipped(self):
        for name in ('admin:index', 'admin:partners_start_owner', 'admin:partners_account', 'admin:partners_contacts',
                     'admin:partners_partnerstation_changelist', 'admin:search'):
            self.assertRedirects(self.client.get(reverse(name)), reverse('admin:partners_start_terms'),
                                 fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse('admin:partners_start_terms')), 'Accept the terms')
        self.assertEqual(self.client.post(reverse('admin:partners_start_terms'), {}).status_code, 422)
        self.assertFalse(TermsDecision.objects.exists())

        self.assertRedirects(self.accept_terms(), reverse('admin:partners_start_owner'),
                             fetch_redirect_response=False)
        decision = TermsDecision.objects.get()
        self.assertEqual((decision.decision, decision.method), ('accept', TermsDecisionMethod.EXPLICIT))
        self.assertEqual(decision.email, 'radio@exemplu.test')
        # The owner of two stations sees the plural wording, kept word for word.
        self.assertIn('titularul stațiilor', decision.consents[0]['text'])
        self.assertRedirects(self.client.get(reverse('admin:index')), reverse('admin:partners_start_owner'),
                             fetch_redirect_response=False)
        self.assertRedirects(self.client.get(reverse('admin:partners_start_terms')),
                             reverse('admin:partners_start_owner'), fetch_redirect_response=False)

        with patch(EMAILS):
            self.assertRedirects(self.identify(), reverse('admin:index'), fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse('admin:index')).status_code, 200)
        self.account.refresh_from_db()
        self.assertIsNotNone(self.account.onboarded_at)

    def test_the_owner_is_an_organization_or_an_individual(self):
        self.accept_terms()
        page = self.client.get(reverse('admin:partners_start_owner')).content.decode()
        self.assertEqual(page.count('name="owner_type"'), 2)
        self.assertIn('A company, an association, a church or another legal entity', page)
        self.assertContains(self.identify(owner_type='company'), 'Choose one of the options.', status_code=422)

    def test_an_organization_names_its_representative(self):
        self.accept_terms()
        response = self.identify(owner_type='organization', tax_id='', representative_name='', representative_role='')
        self.assertContains(response, 'Fill in this field.', status_code=422)
        with patch(EMAILS):
            self.identify(owner_type='organization')
        owner = self.agreement.owner
        owner.refresh_from_db()
        self.assertEqual((owner.owner_type, owner.legal_name, owner.representative_name, owner.representative_role),
                         ('organization', 'Asociația Exemplu', 'Ana Exemplu', 'Președinte'))
        self.agreement.refresh_from_db()
        answer = self.agreement.latest_answer
        self.assertEqual((answer.decision, answer.legal_name, answer.terms_version),
                         (Decision.ACCEPT, 'Asociația Exemplu', '2026-12-09'))
        self.assertEqual(answer.consents, TermsDecision.objects.get().consents)
        self.assertEqual(self.agreement.status, AgreementStatus.ACCEPTED)
        # Nothing about the stations changed: nothing to review.
        self.assertFalse(self.agreement.to_review)
        self.assertEqual(answer.stations.count(), 2)

    def test_an_individual_is_its_own_representative(self):
        self.accept_terms()
        with patch(EMAILS):
            response = self.identify(owner_type=OwnerType.INDIVIDUAL, legal_name='Ion Exemplu', tax_id='',
                                     representative_name='', representative_role='', representative_email='',
                                     representative_phone='0722 000 111')
        self.assertRedirects(response, reverse('admin:index'), fetch_redirect_response=False)
        owner = self.agreement.owner
        owner.refresh_from_db()
        self.assertEqual((owner.representative_name, owner.representative_email, owner.representative_phone),
                         ('Ion Exemplu', 'radio@exemplu.test', '0722 000 111'))

    def test_a_partner_that_answered_on_the_website_resumes_at_its_pages(self):
        # The migration's acceptance and the website's answer: nothing left to do.
        TermsDecision.objects.create(agreement=self.agreement, terms_version=first_version(), decision='accept',
                                     method='explicit')
        with patch(EMAILS):
            self.identify()
        self.assertEqual(self.client.get(reverse('admin:partners_partnerstation_changelist')).status_code, 200)


class StationZeroTests(PortalTestCase):
    """A station whose id is 0 (Aripi Spre Cer has it in production) is a station like any other."""

    def test_its_owner_updates_it_and_the_team_reviews_it(self):
        zero = make_station('aripi-zero', 'Aripi Zero', id=0, email='zero@exemplu.test')
        with patch(EMAILS):
            self.onboard(rc.for_station(zero))
        form = {'name': 'Aripi Zero FM', 'stream_url': zero.stream_url, 'website': 'exemplu.test', 'facebook': '',
                'public_email': '', 'phone': '', 'whatsapp': ''}
        self.assertContains(self.client.get(reverse('admin:partners_partnerstation_changelist')),
                            reverse('admin:partners_partnerstation_change', args=(0,)))
        self.assertContains(self.client.get(reverse('admin:partners_partnerstation_change', args=(0,))),
                            reverse('admin:partners_partnerstation_details', args=(0,)))
        with patch(EMAILS):
            response = self.client.post(reverse('admin:partners_partnerstation_details', args=(0,)), form)
        self.assertRedirects(response, reverse('admin:partners_partnerstation_change', args=(0,)),
                             fetch_redirect_response=False)
        self.agreement.refresh_from_db()
        answer = self.agreement.latest_answer
        self.assertEqual(answer.stations.get(station_id=0).name, 'Aripi Zero FM')
        self.assertIn('0:name', {change.key for change in agreement_changes.changes(answer)})
        agreement_changes.apply(answer, {'0:name'}, None)
        zero.refresh_from_db()
        self.assertEqual(zero.title, 'Aripi Zero FM')


DETAILS = 'admin:partners_partnerstation_details'


class StationOwnerPortalTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        with patch(EMAILS):
            self.onboard(station_agreement('radio-exemplu', 'radio-exemplu-kids'))
        self.station, self.kids = sorted(self.agreement.owner.stations.all(), key=lambda station: station.slug)

    def station_form(self, **overrides):
        data = {'name': self.station.title, 'stream_url': self.station.stream_url, 'website': 'exemplu.test',
                'facebook': '', 'public_email': '', 'phone': '', 'whatsapp': ''}
        data.update(overrides)
        return data

    def record(self, station):
        return reverse('admin:partners_partnerstation_change', args=(station.pk,))

    def test_my_stations_lists_them_and_their_record_pages_offer_the_changes(self):
        page = self.client.get(reverse('admin:partners_partnerstation_changelist'))
        self.assertContains(page, 'Radio Exemplu Kids')
        self.assertContains(page, self.record(self.kids))
        self.assertContains(page, reverse('admin:partners_new_station'))
        record = self.client.get(self.record(self.kids))
        self.assertContains(record, reverse(DETAILS, args=(self.kids.pk,)))
        self.assertContains(record, reverse('admin:partners_partnerstation_remove', args=(self.kids.pk,)))
        self.assertContains(record, 'In the apps' if self.kids.platforms else 'Not shown yet')

    @override_settings(SUPERAPP_THEME_ACCENT='#CF1919')
    def test_the_access_page_wears_the_projects_accent_as_the_admin_does(self):
        self.client.logout()
        newcomer = station_agreement('radio-nou', email='nou@exemplu.test')
        self.assertContains(self.client.get(reverse('admin:partners_access', args=(newcomer.code,))), '--primary:#CF1919')

    def test_a_station_update_waits_for_review_as_an_answer(self):
        with patch(EMAILS) as emails, self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse(DETAILS, args=(self.station.pk,)),
                                        self.station_form(name='Radio Exemplu Nou', phone='0264 123 456',
                                                          logo=png()))
        self.assertRedirects(response, self.record(self.station), fetch_redirect_response=False)
        emails.assert_called_once()
        self.assertEqual(emails.call_args.kwargs, {'signer': False})
        self.agreement.refresh_from_db()
        self.assertTrue(self.agreement.to_review)
        answer = self.agreement.latest_answer
        rows = {row.station_id: row for row in answer.stations.all()}
        self.assertEqual(rows[self.station.pk].name, 'Radio Exemplu Nou')
        self.assertTrue(rows[self.station.pk].artwork)
        self.assertEqual(rows[self.kids.pk].name, 'Radio Exemplu Kids')  # the other stations stay as they are
        self.assertEqual(answer.legal_name, 'Asociația Exemplu')
        self.assertEqual(answer.ip, '127.0.0.1')
        self.assertTrue(answer.session_id)
        keys = {change.key for change in agreement_changes.changes(answer)}
        self.assertIn(f'{self.station.pk}:name', keys)
        self.assertIn(f'{self.station.pk}:artwork', keys)
        self.station.refresh_from_db()
        self.assertEqual(self.station.title, 'Radio Exemplu')  # unchanged until reviewed
        record = self.client.get(self.record(self.station))
        self.assertContains(record, 'Changes in review')
        self.assertContains(record, 'New logo in review')
        # A second change keeps the first one waiting for review.
        with patch(EMAILS):
            self.client.post(reverse(DETAILS, args=(self.kids.pk,)),
                             {**self.station_form(name='Kids Nou', stream_url=self.kids.stream_url)})
        self.agreement.refresh_from_db()
        latest = {row.station_id: row for row in self.agreement.latest_answer.stations.all()}
        self.assertEqual(latest[self.station.pk].name, 'Radio Exemplu Nou')
        self.assertTrue(latest[self.station.pk].artwork)
        self.assertEqual(latest[self.kids.pk].name, 'Kids Nou')
        logo = self.client.get(reverse('admin:partners_partnerstation_logo', args=(self.station.pk,)))
        self.assertEqual((logo.status_code, logo['Content-Type']), (200, 'image/png'))
        self.assertEqual(logo['Content-Security-Policy'], "default-src 'none'")

    def test_the_station_page_has_the_logo_editor_the_stream_check_and_whatsapp_as_the_phone(self):
        page = self.client.get(reverse(DETAILS, args=(self.station.pk,)))
        self.assertContains(page, 'radio_crestin/widgets/widgets.js')
        self.assertContains(page, 'partners/admin.js')
        self.assertContains(page, 'Schimbați sigla')
        self.assertContains(page, 'Același număr ca la telefon')
        policy = page['Content-Security-Policy']
        self.assertIn('blob:', policy)  # hls.js plays the stream it checks through a MediaSource
        self.assertNotIn('blob:', self.client.get(reverse('admin:partners_contacts'))['Content-Security-Policy'])
        with patch(EMAILS):
            self.client.post(reverse(DETAILS, args=(self.station.pk,)),
                             {**self.station_form(phone='0712 345 678', stream_url='stream.exemplu.test/live'),
                              'whatsapp-same': '1'})
        self.agreement.refresh_from_db()
        row = self.agreement.latest_answer.stations.get(station=self.station)
        self.assertEqual((row.whatsapp, row.stream_url), ('0712 345 678', 'https://stream.exemplu.test/live'))

    def test_a_new_logo_waiting_for_review_can_be_dropped(self):
        with patch(EMAILS):
            self.client.post(reverse(DETAILS, args=(self.station.pk,)), self.station_form(logo=png()))
        page = self.client.get(reverse(DETAILS, args=(self.station.pk,)))
        self.assertContains(page, reverse('admin:partners_partnerstation_logo', args=(self.station.pk,)))
        with patch(EMAILS):
            self.client.post(reverse(DETAILS, args=(self.station.pk,)),
                             {**self.station_form(), 'logo-discard': '1'})
        self.agreement.refresh_from_db()
        self.assertFalse(self.agreement.latest_answer.stations.get(station=self.station).artwork)

    def test_the_page_rules_apply(self):
        response = self.client.post(reverse(DETAILS, args=(self.station.pk,)),
                                    self.station_form(name='', phone='abc', facebook='exemplu.test/pagina'))
        self.assertContains(response, 'Fill in this field.', status_code=422)
        self.assertContains(response, 'Check the phone number', status_code=422)
        self.assertContains(response, 'Check the Facebook page address', status_code=422)

    def test_another_owners_station_is_not_found(self):
        other = station_agreement('radio-altul', email='altul@exemplu.test')
        stranger = other.owner.stations.get()
        for name in ('change', 'details', 'remove', 'logo'):
            url = reverse(f'admin:partners_partnerstation_{name}', args=(stranger.pk,))
            self.assertEqual(self.client.get(url).status_code, 404, name)
        self.assertEqual(self.client.post(reverse(DETAILS, args=(stranger.pk,)), self.station_form()).status_code,
                         404)
        self.assertEqual(self.client.get(reverse('admin:partners_producer')).status_code, 404)

    def test_asking_to_remove_a_station(self):
        dialog = self.client.get(reverse('admin:partners_partnerstation_remove', args=(self.kids.pk,)),
                                 HTTP_X_UI_CONTAINER='dialog')
        self.assertContains(dialog, 'Remove Radio Exemplu Kids?')
        with patch(EMAILS):
            self.client.post(reverse('admin:partners_partnerstation_remove', args=(self.kids.pk,)))
        self.agreement.refresh_from_db()
        row = self.agreement.latest_answer.stations.get(station=self.kids)
        self.assertTrue(row.remove)
        self.assertTrue(self.agreement.to_review)
        self.assertContains(self.client.get(self.record(self.kids)), 'Removal requested')
        # Once asked, not again; and never the last station left.
        self.assertEqual(self.client.post(reverse('admin:partners_partnerstation_remove',
                                                  args=(self.kids.pk,))).status_code, 422)

    def test_owner_contacts(self):
        with patch(EMAILS):
            self.client.post(reverse('admin:partners_contacts'), {
                'public_email': 'Contact@Exemplu.test', 'phone': '', 'whatsapp': '0712 345 678'})
        self.agreement.refresh_from_db()
        self.assertEqual(self.agreement.latest_answer.owner_contacts,
                         {'public_email': 'contact@exemplu.test', 'phone': '', 'whatsapp': '0712 345 678'})

    def test_asking_to_add_a_station(self):
        with patch(EMAILS):
            response = self.client.post(reverse('admin:partners_new_station'), {
                'station_name': 'Radio Nou', 'website': 'radionou.test', 'denomination': 'baptist'})
        self.assertRedirects(response, reverse('admin:partners_partnerstation_changelist'),
                             fetch_redirect_response=False)
        message = ContactMessage.objects.get(kind=ContactKind.STATION)
        self.assertEqual((message.station_owner, message.email), (self.agreement.owner, 'ana@exemplu.test'))
        self.assertContains(self.client.get(reverse('admin:partners_new_station')), 'Radio Nou')

    def test_account_shows_the_terms_accepted(self):
        page = self.client.get(reverse('admin:partners_account'))
        self.assertContains(page, 'Termenii pentru stații (2026-12-09)')
        self.assertContains(page, reverse('admin:partners_terms_reject'))
        self.assertContains(page, reverse('account_change_password'))

    def test_the_review_emails_switch_in_the_account(self):
        page = self.client.get(reverse('admin:partners_account'))
        self.assertContains(page, 'name="review_emails"')
        response = self.client.post(reverse('admin:partners_account'), {})
        self.assertRedirects(response, reverse('admin:partners_account'), fetch_redirect_response=False)
        self.agreement.partner_account.refresh_from_db()
        self.assertFalse(self.agreement.partner_account.review_emails)
        self.client.post(reverse('admin:partners_account'), {'review_emails': 'on'})
        self.agreement.partner_account.refresh_from_db()
        self.assertTrue(self.agreement.partner_account.review_emails)

    def test_the_owner_changes_its_details_from_the_account(self):
        self.assertContains(self.client.get(reverse('admin:partners_account_owner')), 'Asociația Exemplu')
        with patch(EMAILS):
            response = self.client.post(reverse('admin:partners_account_owner'),
                                        {**ORGANIZATION, 'legal_name': 'Asociația Exemplu Nouă'})
        self.assertRedirects(response, reverse('admin:partners_account'), fetch_redirect_response=False)
        self.agreement.owner.refresh_from_db()
        self.assertEqual(self.agreement.owner.legal_name, 'Asociația Exemplu Nouă')


class ProducerPortalTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        with patch(EMAILS):
            self.onboard(producer_agreement())

    def test_a_producer_updates_its_details(self):
        self.assertContains(self.client.get(reverse('admin:partners_producer')), 'Grupul Exemplu')
        with patch(EMAILS):
            response = self.client.post(reverse('admin:partners_producer'), {
                'name': 'Grupul Exemplu', 'website': 'grup.test', 'public_email': '', 'catalogue': 'youtube.com/x'})
        self.assertRedirects(response, reverse('admin:partners_producer'), fetch_redirect_response=False)
        self.agreement.refresh_from_db()
        answer = self.agreement.latest_answer
        self.assertEqual((answer.catalogue, answer.website, answer.legal_name),
                         ('youtube.com/x', 'https://grup.test', ORGANIZATION['legal_name']))
        for name in ('admin:partners_contacts', 'admin:partners_new_station'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 404, name)
        self.assertEqual(self.client.get(reverse('admin:partners_partnerstation_changelist')).status_code, 403)

    def test_no_review_emails_switch_for_a_producer(self):
        self.assertNotContains(self.client.get(reverse('admin:partners_account')), 'name="review_emails"')

    def test_counts_as_answered(self):
        self.assertEqual(AgreementAnswer.objects.filter(agreement=self.agreement).count(), 1)
        self.assertFalse(AgreementAnswerStation.objects.exists())
