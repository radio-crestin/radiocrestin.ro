import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse

from superapp.apps.radio_crestin.models import (
    AgreementAnswer, AgreementAnswerStation, AgreementStatus, ContactKind, ContactMessage, Decision, OwnerType, Stations,
)
from superapp.apps.radio_crestin.services import agreement_changes, agreements as rc

from ..models import StationReview, StationReviewKind, TermsDecision, TermsDecisionMethod
from ..services import answers, station_reviews
from .helpers import ORGANIZATION, PortalTestCase, first_version, make_station, producer_agreement, station_agreement

EMAILS = 'superapp.apps.partners.services.answers.send_agreement_answer_emails.delay'


def png(side=600) -> SimpleUploadedFile:
    from io import BytesIO

    from PIL import Image

    out = BytesIO()
    Image.new('RGB', (side, side), (200, 30, 30)).save(out, format='PNG')
    return SimpleUploadedFile('sigla.png', out.getvalue(), content_type='image/png')


class OnboardingTests(PortalTestCase):
    """The first steps after the password: owner, representative (an organization's), terms; then the stations."""

    def setUp(self):
        super().setUp()
        self.agreement = station_agreement('radio-exemplu', 'radio-exemplu-kids')
        self.account = self.sign_in(self.agreement)

    def redirects_to(self, response, name):
        self.assertRedirects(response, reverse(name), fetch_redirect_response=False)

    def test_the_steps_go_in_order_and_cannot_be_skipped(self):
        for name in ('admin:index', 'admin:partners_start_terms', 'admin:partners_start_representative',
                     'admin:partners_account', 'admin:partners_contacts', 'admin:partners_partnerstation_changelist',
                     'admin:search'):
            self.redirects_to(self.client.get(reverse(name)), 'admin:partners_start_owner')
        page = self.client.get(reverse('admin:partners_start_owner')).content.decode()
        self.assertIn('class="el-auth-card"', page)  # the sign-in card: no sidebar, no top bar
        self.assertNotIn('el-sidebar', page)
        self.assertEqual(self.name_owner(legal_name='').status_code, 422)

        self.redirects_to(self.name_owner(), 'admin:partners_start_representative')
        self.redirects_to(self.client.get(reverse('admin:partners_start_terms')),
                          'admin:partners_start_representative')
        self.assertFalse(TermsDecision.objects.exists())
        self.redirects_to(self.name_representative(), 'admin:partners_start_terms')
        terms_page = self.client.get(reverse('admin:partners_start_terms'))
        self.assertContains(terms_page, 'You accept as Ana Exemplu, Președinte, on behalf of Asociația Exemplu.')
        self.assertEqual(self.client.post(reverse('admin:partners_start_terms'), {}).status_code, 422)

        with patch(EMAILS):
            # Each station waits for its review in My stations.
            self.redirects_to(self.accept_terms(), 'admin:partners_partnerstation_changelist')
        decision = TermsDecision.objects.get()
        self.assertEqual((decision.decision, decision.method), ('accept', TermsDecisionMethod.EXPLICIT))
        self.assertEqual(decision.email, 'radio@exemplu.test')
        # The owner of two stations sees the plural wording, kept word for word.
        self.assertIn('titularul stațiilor', decision.consents[0]['text'])
        self.account.refresh_from_db()
        self.assertIsNotNone(self.account.onboarded_at)
        self.assertEqual(self.account.draft, {})
        self.assertEqual(self.client.get(reverse('admin:index')).status_code, 200)

    def test_a_step_done_can_be_changed_before_the_terms(self):
        self.name_owner()
        self.name_representative()
        self.assertEqual(self.client.get(reverse('admin:partners_start_owner')).status_code, 200)
        self.redirects_to(self.name_owner(legal_name='Asociația Alta'), 'admin:partners_start_terms')
        self.assertContains(self.client.get(reverse('admin:partners_start_terms')), 'on behalf of Asociația Alta')

    def test_the_owner_is_an_organization_or_an_individual(self):
        page = self.client.get(reverse('admin:partners_start_owner')).content.decode()
        self.assertEqual(page.count('name="owner_type"'), 2)
        self.assertIn('A company, an association, a church or another legal entity', page)
        self.assertContains(self.name_owner(owner_type='company'), 'Choose one of the options.', status_code=422)
        self.assertContains(self.name_owner(country=''), 'Fill in this field.', status_code=422)

    def test_an_organization_gets_through_without_a_cui_address_or_phone(self):
        page = self.client.get(reverse('admin:partners_start_owner')).content.decode()
        for label in ('Tax identification code (CUI/CIF) (optional)', 'Registration number (optional)',
                      'Contact phone (optional)', 'UCMR-ADA licence or contract number (optional)'):
            self.assertIn(label, page)
        self.redirects_to(self.name_owner(tax_id='', address='', representative_phone=''),
                          'admin:partners_start_representative')
        self.name_representative()
        with patch(EMAILS):
            self.redirects_to(self.accept_terms(), 'admin:partners_partnerstation_changelist')
        self.account.refresh_from_db()
        self.assertIsNotNone(self.account.onboarded_at)  # not sent back to the owner's step
        self.assertEqual(self.client.get(reverse('admin:index')).status_code, 200)

    def test_the_name_and_address_read_as_the_chosen_owner_types(self):
        organization = self.name_owner(country='').content.decode()  # an error: the page comes back with the choice
        self.assertIn('>Organization&#x27;s name</label>', organization)
        self.assertIn('placeholder="e.g. Elim Christian Association"', organization)
        self.assertIn('>Registered office address (optional)</label>', organization)
        person = self.name_owner(owner_type='individual', legal_name='').content.decode()
        self.assertIn('>Full name</label>', person)
        self.assertIn('placeholder="e.g. Ion Popescu"', person)
        self.assertIn('>Home address (optional)</label>', person)
        self.assertNotIn('Organization&#x27;s name</label>', person)
        # The page switches them as the radio changes (admin.js): every type's words, from the page itself.
        self.assertIn('data-owner-wording="{&quot;legal_name&quot;: {&quot;id&quot;: &quot;id_legal_name&quot;', person)
        self.assertIn('&quot;organization&quot;: [&quot;Organization&#x27;s name&quot;', person)

    def test_an_organization_names_its_representative_without_an_email(self):
        self.name_owner()
        page = self.client.get(reverse('admin:partners_start_representative')).content.decode()
        self.assertIn('name="representative_name"', page)
        self.assertNotIn('email', page.split('<form', 1)[1].split('</form>', 1)[0])
        self.assertContains(self.name_representative(representative_role=''), 'Fill in this field.', status_code=422)
        self.name_representative()
        with patch(EMAILS) as emails, self.captureOnCommitCallbacks(execute=True):
            self.accept_terms()
        emails.assert_called_once()
        owner = self.agreement.owner
        owner.refresh_from_db()
        self.assertEqual((owner.owner_type, owner.legal_name, owner.representative_name, owner.representative_role),
                         ('organization', 'Asociația Exemplu', 'Ana Exemplu', 'Președinte'))
        self.assertFalse(hasattr(owner, 'representative_email'))
        self.agreement.refresh_from_db()
        answer = self.agreement.latest_answer
        self.assertEqual((answer.decision, answer.legal_name, answer.representative_email, answer.terms_version),
                         (Decision.ACCEPT, 'Asociația Exemplu', '', '2026-12-09'))
        self.assertEqual(answer.consents, TermsDecision.objects.get().consents)
        self.assertEqual(self.agreement.status, AgreementStatus.ACCEPTED)
        # Nothing about the stations changed: nothing to review.
        self.assertFalse(self.agreement.to_review)
        self.assertEqual(answer.stations.count(), 2)

    def test_the_signers_copy_goes_to_the_login(self):
        from superapp.apps.radio_crestin.services.agreement_emails import confirmation_email, team_email

        self.name_owner()
        self.name_representative()
        with patch(EMAILS):
            self.accept_terms()
        answer = AgreementAnswer.objects.get()
        self.assertEqual(confirmation_email(answer).to, ['radio@exemplu.test'])
        self.assertIn('Ana Exemplu <radio@exemplu.test>', team_email(answer).body)

    def test_a_persons_address_and_phone_are_optional(self):  # an organization's too: the test above
        person = self.name_owner(owner_type=OwnerType.INDIVIDUAL, legal_name='Ion Exemplu', tax_id='', address='',
                                 representative_phone='')
        self.redirects_to(person, 'admin:partners_start_terms')
        page = self.client.get(reverse('admin:partners_start_owner')).content.decode()
        self.assertIn('>Home address (optional)</label>', page)
        self.assertIn('>Contact phone (optional)</label>', page)
        with patch(EMAILS):
            self.accept_terms()
        from superapp.apps.radio_crestin.models import Agreement

        from ..services import answers

        agreement = Agreement.objects.get(pk=self.agreement.pk)  # its latest answer read again
        self.assertTrue(answers.ownership_complete(agreement))
        self.assertEqual((agreement.owner.address, agreement.owner.representative_phone), ('', ''))

    def test_rights_are_a_list_of_choices_kept_as_text(self):
        both = self.name_owner(rights_info=['own_content', 'upfr'])
        self.assertContains(both, 'leaves the other options out', status_code=422)
        self.assertContains(both, 'value="upfr" id="id_rights_info_2" checked', status_code=422)
        self.assertContains(both, 'name="rights_info-upfr" value="nr. 12/2024"', status_code=422)
        self.assertContains(self.name_owner(rights_info=[]), 'Choose at least one option.', status_code=422)
        self.assertContains(self.name_owner(rights_info=[]), 'We obtained the composers&#x27; approval',
                            status_code=422)
        self.assertContains(self.name_owner(rights_info=['other']), 'Write which other rights or licences.',
                            status_code=422)
        self.name_owner(rights_info=['ucmr_ada', 'upfr', 'other'], **{'rights_info-ucmr_ada': 'nr. 1/2025',
                                                                       'rights_info-other': 'Contract cu artiștii'})
        self.account.refresh_from_db()
        self.assertEqual(self.account.draft['owner']['rights_info'],
                         'UCMR-ADA: nr. 1/2025\nUPFR: nr. 12/2024\nAltele: Contract cu artiștii')
        self.name_owner(rights_info=['composers'])
        self.account.refresh_from_db()
        self.assertEqual(self.account.draft['owner']['rights_info'], 'Am obținut aprobarea compozitorilor')

    def test_the_rights_given_before_are_ticked_again(self):
        owner = self.agreement.owner
        owner.rights_info = 'CREDIDAM: nr. 3/2021\nLicență veche, scrisă de mână'
        owner.save(update_fields=['rights_info'])
        page = self.client.get(reverse('admin:partners_start_owner')).content.decode()
        self.assertIn('value="credidam" id="id_rights_info_1" checked', page)
        self.assertIn('name="rights_info-credidam" value="nr. 3/2021"', page)
        self.assertIn('value="other" id="id_rights_info_5" checked', page)
        self.assertIn('>Licență veche, scrisă de mână</textarea>', page)

    def test_an_individual_has_no_representative_step(self):
        self.redirects_to(self.name_owner(owner_type=OwnerType.INDIVIDUAL, legal_name='Ion Exemplu', tax_id='',
                                          representative_phone='0722 000 111'), 'admin:partners_start_terms')
        self.redirects_to(self.client.get(reverse('admin:partners_start_representative')),
                          'admin:partners_start_terms')
        page = self.client.get(reverse('admin:partners_start_terms')).content.decode()
        self.assertIn('You accept as Ion Exemplu, the owner.', page)
        self.assertNotIn('Representative', page.split('aria-label="Steps"', 1)[1].split('</ol>', 1)[0])
        with patch(EMAILS):
            self.accept_terms()
        owner = self.agreement.owner
        owner.refresh_from_db()
        self.assertEqual((owner.owner_type, owner.representative_name, owner.representative_role,
                          owner.representative_phone, owner.tax_id),
                         ('individual', 'Ion Exemplu', 'Titular', '0722 000 111', ''))

    def test_turning_into_an_individual_drops_the_representative_given(self):
        self.name_owner()
        self.name_representative()
        self.name_owner(owner_type=OwnerType.INDIVIDUAL, legal_name='Ion Exemplu')
        self.account.refresh_from_db()
        self.assertNotIn('representative', self.account.draft)

    def test_a_partner_that_answered_on_the_website_has_nothing_to_do(self):
        # The migration's acceptance and the website's answer: the first steps are done.
        TermsDecision.objects.create(agreement=self.agreement, terms_version=first_version(), decision='accept',
                                     method='explicit')
        with patch(EMAILS):
            from superapp.apps.partners.services import answers, evidence

            answers.save_ownership(self.agreement, ORGANIZATION, evidence.Evidence())
        self.assertEqual(self.client.get(reverse('admin:partners_partnerstation_changelist')).status_code, 200)


class StationReviewTests(PortalTestCase):
    """Each of its stations waits for the owner's review until the owner saves its details or confirms them (the
    user: "in the table the station needs a review"): the station page's banner, My stations' tab and count, Home's
    card. No guide after the first steps any more."""

    def setUp(self):
        super().setUp()
        with patch(EMAILS):
            self.onboard(station_agreement('radio-unu', 'radio-doi', 'radio-trei'))
        self.unu, self.doi, self.trei = (self.agreement.owner.stations.get(slug=slug)
                                         for slug in ('radio-unu', 'radio-doi', 'radio-trei'))

    def form(self, station, **overrides):
        return {'name': station.title, 'stream_url': station.stream_url, 'website': 'exemplu.test', 'facebook': '',
                'public_email': '', 'phone': '', 'whatsapp': '', **overrides}

    def confirm(self, station):
        """Its review sent back unchanged: the details are confirmed."""
        return self.client.post(reverse('admin:partners_partnerstation_confirm', args=(station.pk,)),
                                answers.station_values(self.agreement, station))

    def pending(self):
        return {station.slug for station in station_reviews.pending(self.agreement.owner)}

    def test_every_station_waits_for_the_owners_review_after_the_first_steps(self):
        self.assertEqual(self.pending(), {'radio-unu', 'radio-doi', 'radio-trei'})
        rows = station_reviews.annotate(Stations.objects.filter(owner=self.agreement.owner))
        self.assertTrue(all(station.needs_review for station in rows))
        self.assertEqual(Stations.objects.filter(owner=self.agreement.owner).filter(
            station_reviews.needs_review_q()).count(), 3)

    def test_the_guides_old_addresses_go_to_my_stations_or_the_stations_review(self):
        self.assertRedirects(self.client.get('/portal/partener/incepe/statii/'),
                             reverse('admin:partners_partnerstation_changelist'), fetch_redirect_response=False)
        self.assertRedirects(self.client.get(f'/portal/partener/incepe/statii/{self.doi.pk}/'),
                             reverse('admin:partners_partnerstation_change', args=(self.doi.pk,)),
                             fetch_redirect_response=False)

    def test_saving_a_section_reviews_it_and_records_who_and_when(self):
        public = reverse('admin:partners_partnerstation_section', args=(self.unu.pk, 'public'))
        with patch(EMAILS):
            self.client.post(public, self.form(self.unu, name='Radio Unu FM'), **DIALOG)
        review = StationReview.objects.get(station=self.unu)
        self.assertEqual((review.kind, review.agreement, review.email, review.ip),
                         (StationReviewKind.SAVED, self.agreement, 'radio@exemplu.test', '127.0.0.1'))
        self.assertEqual(self.pending(), {'radio-doi', 'radio-trei'})
        # Its review, changed: saved and confirmed (the lead, 2026-12-12).
        with patch(EMAILS):
            self.client.post(edit(self.trei.pk), self.form(self.trei, name='Radio Trei FM'), **DIALOG)
        self.assertEqual(StationReview.objects.get(station=self.trei).kind, StationReviewKind.CONFIRMED)
        # An invalid form reviews nothing.
        self.client.post(edit(self.doi.pk), self.form(self.doi, name=''), **DIALOG)
        self.assertIn('radio-doi', self.pending())

    def test_the_station_page_asks_for_it_and_the_details_are_correct_reviews_it(self):
        page = self.client.get(reverse('admin:partners_partnerstation_change', args=(self.doi.pk,)))
        self.assertContains(page, 'Check this station')
        self.assertContains(page, reverse('admin:partners_partnerstation_confirm', args=(self.doi.pk,)))
        response = self.confirm(self.doi)
        self.assertRedirects(response, reverse('admin:partners_partnerstation_change', args=(self.doi.pk,)),
                             fetch_redirect_response=False)
        review = StationReview.objects.get(station=self.doi)
        self.assertEqual((review.kind, review.reviewed_by_id), (StationReviewKind.CONFIRMED,
                                                                 self.agreement.partner_account.user_id))
        self.assertNotContains(self.client.get(reverse('admin:partners_partnerstation_change', args=(self.doi.pk,))),
                               'Check this station')
        self.confirm(self.doi)  # once is enough
        self.assertEqual(StationReview.objects.filter(station=self.doi).count(), 1)
        # Only its own stations.
        other = station_agreement('radio-altul', email='altul@exemplu.test').owner.stations.get()
        self.assertEqual(self.confirm(other).status_code, 404)
        self.assertFalse(StationReview.objects.filter(station=other).exists())

    def test_home_offers_the_stations_to_review_until_none_is_left(self):
        # The lead: one station is named and opens its page; several are counted and open the "To check" tab.
        to_check = f"{reverse('admin:partners_partnerstation_changelist')}?view=to_check"
        home = self.client.get(reverse('admin:index'))
        self.assertContains(home, "Complete your stations' details")
        self.assertContains(home, 'All 3 of your stations are waiting for your review')
        self.assertContains(home, f'href="{to_check}"')
        self.confirm(self.unu)
        self.assertContains(self.client.get(reverse('admin:index')),
                            '2 of your 3 stations are waiting for your review')
        self.confirm(self.doi)
        home = self.client.get(reverse('admin:index'))
        self.assertContains(home, 'The station Radio Trei is waiting for your review: check what listeners see.')
        # Its page, where its review waits.
        self.assertContains(home, f'href="{reverse("admin:partners_partnerstation_change", args=(self.trei.pk,))}"')
        self.assertNotContains(home, f'href="{to_check}"')
        self.confirm(self.trei)
        self.assertNotContains(self.client.get(reverse('admin:index')), "Complete your stations")

    def test_my_stations_counts_the_stations_that_need_a_review(self):
        # The user: "display a counter near stations with the stations needing a review" (radio_crestin/sidebar.py
        # PARTNER_COUNTS shows the callable's number).
        from django.test import RequestFactory

        from ..badges import stations_to_review

        def count():  # as the sidebar on each page: a request of its own, its user read again
            request = RequestFactory().get('/portal/')
            request.user = get_user_model().objects.get(pk=self.agreement.partner_account.user_id)
            return stations_to_review(request)

        self.assertEqual(count(), 3)
        with self.assertNumQueries(2):  # the user and its account; the count is cached
            self.assertEqual(count(), 3)
        self.confirm(self.unu)
        self.assertEqual(count(), 2)
        with patch(EMAILS):
            self.client.post(edit(self.doi.pk), self.form(self.doi), **DRAWER)
        self.assertEqual(count(), 1)
        # A station given to the owner by staff waits for its review at once.
        make_station('radio-patru', owner=self.agreement.owner)
        self.assertEqual(count(), 2)

    def test_a_station_moved_to_another_owner_needs_that_owners_review(self):
        self.confirm(self.unu)
        other = station_agreement('radio-altul', email='altul@exemplu.test')
        self.unu.owner = other.owner
        self.unu.save(update_fields=['owner'])
        self.assertTrue(station_reviews.is_pending(self.unu))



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
        self.assertContains(self.client.get(reverse('admin:partners_partnerstation_change', args=(0,))), edit(0))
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


DETAILS = 'admin:partners_partnerstation_details'  # the old page; a form posted there still saves


def edit(station_id) -> str:
    """The station's whole form: its review (views/station_review.py; a page without JavaScript). The drawer of
    2026-12-11 is gone (the user, 2026-12-12: each section's pencil changes it)."""
    return reverse('admin:partners_partnerstation_confirm', args=(station_id,))


def old_edit(station_id) -> str:
    """The whole form's old drawer address (2026-12-11)."""
    return f"{reverse('admin:partners_partnerstation_change', args=(station_id,))}?_edit=1"


DRAWER = {'HTTP_X_UI_CONTAINER': 'drawer'}
DIALOG = {'HTTP_X_UI_CONTAINER': 'dialog', 'HTTP_HX_REQUEST': 'true'}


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
        self.assertContains(record, reverse('admin:partners_partnerstation_section', args=(self.kids.pk, 'public')))
        self.assertContains(record, reverse('admin:partners_partnerstation_remove', args=(self.kids.pk,)))
        self.assertContains(record, 'In the apps' if self.kids.platforms else 'Not shown yet')

    @override_settings(SUPERAPP_THEME_ACCENT='#CF1919')
    def test_the_access_page_wears_the_projects_accent_as_the_admin_does(self):
        self.client.logout()
        newcomer = station_agreement('radio-nou', email='nou@exemplu.test')
        self.assertContains(self.client.get(reverse('admin:partners_access', args=(newcomer.code,))), '--primary:#CF1919')

    def test_a_station_update_waits_for_review_as_an_answer(self):
        with patch(EMAILS) as emails, self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(edit(self.station.pk),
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
            self.client.post(edit(self.kids.pk),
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
        page = self.client.get(edit(self.station.pk))
        self.assertContains(page, 'radio_crestin/widgets/widgets.js')
        self.assertContains(page, 'partners/admin.js')
        self.assertContains(page, 'Change the logo')
        self.assertContains(page, 'Same number as the phone')
        policy = page['Content-Security-Policy']
        self.assertIn('blob:', policy)  # hls.js plays the stream it checks through a MediaSource
        self.assertNotIn('blob:', self.client.get(reverse('admin:partners_contacts'))['Content-Security-Policy'])
        with patch(EMAILS):
            self.client.post(edit(self.station.pk),
                             {**self.station_form(phone='0712 345 678', stream_url='stream.exemplu.test/live'),
                              'whatsapp-same': '1'})
        self.agreement.refresh_from_db()
        row = self.agreement.latest_answer.stations.get(station=self.station)
        self.assertEqual((row.whatsapp, row.stream_url), ('0712 345 678', 'https://stream.exemplu.test/live'))

    def test_a_new_logo_waiting_for_review_can_be_dropped(self):
        with patch(EMAILS):
            self.client.post(edit(self.station.pk), self.station_form(logo=png()))
        page = self.client.get(edit(self.station.pk))
        self.assertContains(page, reverse('admin:partners_partnerstation_logo', args=(self.station.pk,)))
        with patch(EMAILS):
            self.client.post(edit(self.station.pk),
                             {**self.station_form(), 'logo-discard': '1'})
        self.agreement.refresh_from_db()
        self.assertFalse(self.agreement.latest_answer.stations.get(station=self.station).artwork)

    def test_the_page_rules_apply(self):
        response = self.client.post(edit(self.station.pk),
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
        self.assertEqual(self.client.post(edit(stranger.pk), self.station_form()).status_code,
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
            response = self.client.post(reverse('admin:partners_contacts'), {
                'public_email': 'Contact@Exemplu.test', 'phone': '', 'whatsapp': '0712 345 678'})
        self.agreement.refresh_from_db()
        self.assertEqual(self.agreement.latest_answer.owner_contacts,
                         {'public_email': 'contact@exemplu.test', 'phone': '', 'whatsapp': '0712 345 678'})
        # The public contacts are a section of My account (the user: "datele de contact publice should be in contul
        # meu"): their page goes back there, and My account shows them with a way to change them.
        self.assertRedirects(response, reverse('admin:partners_account'), fetch_redirect_response=False)
        account = self.client.get(reverse('admin:partners_account'))
        self.assertContains(account, 'Public contacts')
        self.assertContains(account, 'contact@exemplu.test')
        self.assertContains(account, f'href="{reverse("admin:partners_contacts")}" data-ui-dialog')
        # The station's public section links them (its review's dialog leaves the note out: RADIO-043).
        section = self.client.get(reverse('admin:partners_partnerstation_section', args=(self.station.pk, 'public')),
                                  **DIALOG)
        self.assertContains(section, f'href="{reverse("admin:partners_account")}#contacts"')

    def test_every_field_of_a_form_inside_the_admin_has_the_same_size(self):
        # The admin's own size inside it; the sign-in card's large one only in the first steps.
        for url in (reverse('admin:partners_contacts'), reverse('admin:partners_account_owner'),
                    reverse('admin:partners_new_station'), edit(self.station.pk)):
            with self.subTest(url):
                html = self.client.get(url, **(DRAWER if '_edit' in url else {})).content.decode()
                self.assertIn('el-input', html)
                self.assertNotIn('el-input-lg', html)

    def test_a_station_opens_its_page_with_no_whole_form(self):
        # The user: "you will open the station from …/partnerstation/<id>/change/": a row opens the station's page;
        # "remove the button modifica datele": each section's pencil changes its fields.
        page = self.client.get(reverse('admin:partners_partnerstation_changelist'))
        self.assertContains(page, reverse('admin:partners_partnerstation_change', args=(self.kids.pk,)))
        self.assertNotContains(page, 'data-row-link data-ui-drawer')
        record = self.client.get(reverse('admin:partners_partnerstation_change', args=(self.kids.pk,)))
        html = record.content.decode()
        self.assertNotIn('Change details', html)
        self.assertNotIn('_edit=1', html)
        self.assertNotIn('data-ui-shortcut="e"', html)
        # The widgets' script is on the list before Alpine starts (a full load, never a boosted swap), with the
        # stream check's policy.
        from django.urls import resolve

        from superapp.apps.admin_portal.ui.htmx import is_boost_safe

        self.assertFalse(is_boost_safe(resolve(reverse('admin:partners_partnerstation_changelist'))))
        self.assertContains(page, 'radio_crestin/widgets/widgets.js')
        self.assertIn('blob:', page['Content-Security-Policy'])
        # Its review, in the dialog: the frame, the station's fields at the admin's size, posting back into it.
        dialog = self.client.get(edit(self.kids.pk), **DIALOG)
        self.assertContains(dialog, 'data-ui-frame')
        self.assertContains(dialog, 'Radio Exemplu Kids')
        self.assertContains(dialog, 'hx-post="' + edit(self.kids.pk) + '"')
        self.assertNotContains(dialog, '<html')
        self.assertNotContains(dialog, 'el-input-lg')
        self.assertIn('blob:', dialog['Content-Security-Policy'])

    def test_saving_in_the_review_loads_the_page_again_and_an_invalid_form_stays(self):
        invalid = self.client.post(edit(self.kids.pk), self.station_form(name='', stream_url=self.kids.stream_url),
                                   **DIALOG)
        self.assertEqual(invalid.status_code, 422)
        self.assertContains(invalid, 'data-ui-frame', status_code=422)
        with patch(EMAILS):
            saved = self.client.post(edit(self.kids.pk), self.station_form(name='Kids FM',
                                                                           stream_url=self.kids.stream_url), **DIALOG)
        self.assertEqual((saved.status_code, saved['HX-Redirect']), (204, self.record(self.kids)))
        self.agreement.refresh_from_db()
        self.assertEqual(self.agreement.latest_answer.stations.get(station=self.kids).name, 'Kids FM')
        self.assertContains(self.client.get(self.record(self.kids)), 'We’ll review them before publishing them')

    def test_the_whole_forms_old_addresses_open_the_station_page(self):
        with patch(EMAILS):  # a form posted from the old page, or the old drawer, still saves
            self.client.post(reverse(DETAILS, args=(self.kids.pk,)),
                             self.station_form(name='Kids Vechi', stream_url=self.kids.stream_url))
            self.client.post(old_edit(self.station.pk), self.station_form(name='Exemplu Vechi'))
        self.agreement.refresh_from_db()
        rows = {row.station_id: row.name for row in self.agreement.latest_answer.stations.all()}
        self.assertEqual((rows[self.kids.pk], rows[self.station.pk]), ('Kids Vechi', 'Exemplu Vechi'))
        self.assertEqual(self.client.get(reverse(DETAILS, args=(make_station('radio-strain').pk,))).status_code, 404)
        for url in (reverse(DETAILS, args=(self.kids.pk,)), old_edit(self.kids.pk)):
            with self.subTest(url):
                self.assertRedirects(self.client.get(url), self.record(self.kids), fetch_redirect_response=False)
        self.assertContains(self.client.get(self.record(self.kids)), 'radio_crestin/widgets/widgets.js')

    def test_another_partners_station_is_a_404_in_the_drawer_too(self):
        other = make_station('radio-altul', 'Radio Altul')
        self.assertEqual(self.client.get(edit(other.pk), **DRAWER).status_code, 404)

    def test_asking_to_add_a_station(self):
        with patch(EMAILS):
            response = self.client.post(reverse('admin:partners_new_station'), {
                'station_name': 'Radio Nou', 'website': 'radionou.test', 'denomination': 'baptist'})
        self.assertRedirects(response, reverse('admin:partners_partnerstation_changelist'),
                             fetch_redirect_response=False)
        message = ContactMessage.objects.get(kind=ContactKind.STATION)
        # From the representative, at the account's address (where we write back).
        self.assertEqual((message.station_owner, message.name, message.email),
                         (self.agreement.owner, 'Ana Exemplu', 'radio@exemplu.test'))
        self.assertContains(self.client.get(reverse('admin:partners_new_station')), 'Radio Nou')

    def test_account_shows_the_terms_accepted(self):
        page = self.client.get(reverse('admin:partners_account'))
        self.assertContains(page, 'Termenii pentru stații (2026-12-09)')
        self.assertContains(page, reverse('admin:partners_account_delete'))
        self.assertContains(page, reverse('account_change_password'))

    def test_the_review_emails_switch_in_the_account(self):
        page = self.client.get(reverse('admin:partners_account'))
        self.assertContains(page, f'href="{reverse("admin:partners_account_emails")}" data-ui-dialog')
        dialog = self.client.get(reverse('admin:partners_account_emails'), **DIALOG)
        self.assertContains(dialog, 'name="review_emails"')
        response = self.client.post(reverse('admin:partners_account_emails'), {}, **DIALOG)
        self.assertEqual(json.loads(response['HX-Trigger']), {'ui:saved': {'refresh': ['account-emails']}})
        self.agreement.partner_account.refresh_from_db()
        self.assertFalse(self.agreement.partner_account.review_emails)
        self.client.post(reverse('admin:partners_account_emails'), {'review_emails': 'on'})  # a page without JS
        self.agreement.partner_account.refresh_from_db()
        self.assertTrue(self.agreement.partner_account.review_emails)

    def test_each_section_of_my_account_changes_in_a_dialog_and_comes_back_alone(self):
        # The user: "when editing .../partener/cont/ make sure to open in a modal and not go to their own page".
        page = self.client.get(reverse('admin:partners_account'))
        for name in ('admin:partners_account_owner', 'admin:partners_contacts', 'admin:partners_account_emails',
                     'account_change_password', 'admin:partners_account_delete'):
            self.assertContains(page, f'href="{reverse(name)}"', msg_prefix=name)
        html = page.content.decode()
        main = html[html.index('id="main-content"'):]  # the page's own sections (the account menu adds its own)
        self.assertEqual(main.count('data-ui-dialog'), 5)
        # The forms' scripts are on the page: a dialog's never run.
        self.assertContains(page, 'partners/admin.js')
        self.assertContains(page, 'radio_crestin/widgets/widgets.js')
        # In the dialog: the frame and the form; its problems stay in it.
        dialog = self.client.get(reverse('admin:partners_account_owner'), **DIALOG)
        self.assertContains(dialog, 'data-ui-frame')
        self.assertContains(dialog, 'partnerOwnerForm')
        self.assertNotContains(dialog, '<html')
        invalid = self.client.post(reverse('admin:partners_account_owner'), {**ORGANIZATION, 'legal_name': ''},
                                   **DIALOG)
        self.assertEqual(invalid.status_code, 422)
        self.assertContains(invalid, 'data-ui-frame', status_code=422)
        # Saved: the dialog closes and only the section loads again, with the toast.
        with patch(EMAILS):
            saved = self.client.post(reverse('admin:partners_account_owner'),
                                     {**ORGANIZATION, 'legal_name': 'Asociația Exemplu Nouă'}, **DIALOG)
        self.assertEqual(json.loads(saved['HX-Trigger']), {'ui:saved': {'refresh': ['account-owner']}})
        section = self.client.get(reverse('admin:partners_account'), HTTP_HX_REQUEST='true',
                                  HTTP_HX_TARGET='account-owner')
        html = section.content.decode()
        self.assertIn('Asociația Exemplu Nouă', html)
        self.assertIn('id="account-owner"', html)
        self.assertNotIn('id="contacts"', html)
        self.assertIn("The owner&#x27;s details are saved.", html)
        with patch(EMAILS):
            saved = self.client.post(reverse('admin:partners_contacts'), {'public_email': 'radio@exemplu.test'},
                                     **DIALOG)
        self.assertEqual(json.loads(saved['HX-Trigger']), {'ui:saved': {'refresh': ['contacts']}})

    def test_the_owner_changes_its_details_from_the_account(self):
        self.assertContains(self.client.get(reverse('admin:partners_account_owner')), 'Asociația Exemplu')
        with patch(EMAILS):
            response = self.client.post(reverse('admin:partners_account_owner'),
                                        {**ORGANIZATION, 'legal_name': 'Asociația Exemplu Nouă'})
        self.assertRedirects(response, reverse('admin:partners_account'), fetch_redirect_response=False)
        self.agreement.owner.refresh_from_db()
        self.assertEqual(self.agreement.owner.legal_name, 'Asociația Exemplu Nouă')


class ProducerOnboardingTests(PortalTestCase):
    def test_a_producer_goes_password_owner_terms_then_home(self):
        self.agreement = producer_agreement()
        self.sign_in(self.agreement)
        steps = self.client.get(reverse('admin:partners_start_owner')).content.decode()
        self.assertNotIn('Stations', steps.split('aria-label="Steps"', 1)[1].split('</ol>', 1)[0])
        # A producer's rights: its own choices, not a radio's licences.
        self.assertIn('I hold the rights to the songs I send', steps)
        self.assertNotIn('UCMR-ADA', steps)
        self.assertContains(self.name_owner(owner_type=OwnerType.INDIVIDUAL, legal_name='Ana Cântăreața', tax_id='',
                                            rights_info=['label']),
                            'Write the record label&#x27;s or distributor&#x27;s name.', status_code=422)
        self.assertRedirects(self.name_owner(owner_type=OwnerType.INDIVIDUAL, legal_name='Ana Cântăreața', tax_id=''),
                             reverse('admin:partners_start_terms'), fetch_redirect_response=False)
        with patch(EMAILS):
            self.assertRedirects(self.accept_terms(), reverse('admin:index'), fetch_redirect_response=False)
        answer = self.agreement.answers.latest('created_at')
        self.assertEqual((answer.legal_name, answer.representative_name, answer.representative_email),
                         ('Ana Cântăreața', 'Ana Cântăreața', ''))
        self.assertEqual(answer.rights_info, 'Dețin drepturile asupra melodiilor trimise')


class NoRepresentativeEmailTests(PortalTestCase):
    """The user: "representative email can be removed". No page asks for it, the owner has none; an answer signed
    before keeps its own (evidence)."""

    def test_no_page_or_owner_asks_for_it(self):
        from django.contrib.auth import get_user_model

        from superapp.apps.radio_crestin.models import StationOwner

        self.assertNotIn('representative_email', [field.name for field in StationOwner._meta.get_fields()])
        with patch(EMAILS):
            self.onboard(station_agreement('radio-exemplu'))
        self.assertNotContains(self.client.get(reverse('admin:partners_account_owner')), 'representative_email')
        staff = get_user_model().objects.create_superuser(email='echipa@exemplu.test', password='x')
        self.client.force_login(staff)
        page = self.client.get(reverse('admin:radio_crestin_stationowner_change', args=(self.agreement.owner_id,)))
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'representative_email')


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

    def test_a_producer_changes_its_rights_in_my_account(self):
        page = self.client.get(reverse('admin:partners_account_owner')).content.decode()
        self.assertIn('value="own_rights" id="id_rights_info_0" checked', page)
        with patch(EMAILS):
            self.client.post(reverse('admin:partners_account_owner'), {
                **ORGANIZATION, 'rights_info': ['label'], 'rights_info-label': 'Casa Exemplu'})
        self.agreement.refresh_from_db()
        self.assertEqual(self.agreement.latest_answer.rights_info, 'Prin casa de discuri sau distribuitor: Casa Exemplu')

    def test_no_review_emails_switch_for_a_producer(self):
        self.assertNotContains(self.client.get(reverse('admin:partners_account')), 'name="review_emails"')

    def test_counts_as_answered(self):
        self.assertEqual(AgreementAnswer.objects.filter(agreement=self.agreement).count(), 1)
        self.assertFalse(AgreementAnswerStation.objects.exists())


class StationSectionDialogTests(PortalTestCase):
    """The station page's "Public details" and "Listening" pencils (the user: "editing a page section to open it in a
    modal"): only that section's fields, saved as the whole form is (an answer for staff's review; the station
    reviewed)."""

    DIALOG = {'HTTP_X_UI_CONTAINER': 'dialog', 'HTTP_HX_REQUEST': 'true'}

    def setUp(self):
        super().setUp()
        self.agreement = station_agreement('radio-unu')
        self.client.force_login(self.ready_account(self.agreement).user)
        self.station = self.agreement.owner.stations.get()

    def url(self, key, station=None):
        return reverse('admin:partners_partnerstation_section', args=((station or self.station).pk, key))

    def answer_row(self):
        self.agreement.refresh_from_db()
        return self.agreement.latest_answer.stations.get(station=self.station)

    def test_each_dialog_asks_only_its_fields(self):
        public = self.client.get(self.url('public'), **self.DIALOG).content.decode()
        self.assertIn('data-ui-frame', public)
        # Every field the page's "Public details" shows (the user, 2026-12-12: no whole form any more).
        for name in ('name', 'website', 'facebook', 'public_email', 'phone', 'whatsapp', 'logo', 'description',
                     'description_action_title', 'description_link', 'rss_feed'):
            self.assertIn(f'name="{name}"', public)
        self.assertNotIn('name="stream_url"', public)
        listening = self.client.get(self.url('listening'), **self.DIALOG).content.decode()
        self.assertIn('name="stream_url"', listening)
        self.assertNotIn('name="website"', listening)

    def test_saving_a_section_keeps_the_other_fields_and_reviews_the_station(self):
        with patch(EMAILS):
            response = self.client.post(self.url('public'), {'name': self.station.title,
                                                             'website': 'https://nou.exemplu.test',
                                                             'facebook': '', 'public_email': '', 'phone': '',
                                                             'whatsapp': ''}, **self.DIALOG)
        self.assertEqual(response.status_code, 204)
        self.assertIn('ui:saved', response['HX-Trigger'])
        row = self.answer_row()
        self.assertEqual((row.website, row.name, row.stream_url),
                         ('https://nou.exemplu.test', self.station.title, self.station.stream_url))
        self.assertEqual(StationReview.objects.get(station=self.station).kind, StationReviewKind.SAVED)
        self.assertTrue(self.agreement.to_review)  # staff check it, as the whole form's

    def test_the_listening_dialog_requires_its_address(self):
        response = self.client.post(self.url('listening'), {'stream_url': ''}, **self.DIALOG)
        self.assertEqual(response.status_code, 422)
        self.assertContains(response, 'data-ui-frame', status_code=422)
        self.assertFalse(StationReview.objects.filter(station=self.station).exists())

    def test_unknown_sections_and_others_stations_are_404(self):
        self.assertEqual(self.client.get(self.url('technical')).status_code, 404)
        other = station_agreement('radio-altul', email='altul@exemplu.test').owner.stations.get()
        self.assertEqual(self.client.get(self.url('public', other)).status_code, 404)
