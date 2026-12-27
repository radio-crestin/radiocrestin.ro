"""A station's review (views/station_review.py; the lead, 2026-12-12): first on the station's page while the station
waits, with the progress across the owner's stations; a dialog with every detail the owner answers for as an input
("all the fields should be directly editable"); „Confirm datele” saves what changed and records the review in one
step, or only confirms; it opens only from its button."""
from unittest.mock import patch

from django.urls import reverse

from superapp.apps.radio_crestin.models import AgreementAnswer, Stations
from superapp.apps.radio_crestin.services import agreement_changes

from ..models import StationReview, StationReviewKind
from ..services import answers, station_reviews
from ..forms import StationForm, station_skeleton
from ..views.station_review import review_skeleton
from .helpers import PortalTestCase, station_agreement
from .test_portal import DIALOG, EMAILS


def page(station_id) -> str:
    return reverse('admin:partners_partnerstation_change', args=(station_id,))


def review(station_id) -> str:
    return reverse('admin:partners_partnerstation_confirm', args=(station_id,))


class StationReviewDialogTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        agreement = station_agreement('radio-unu', 'radio-doi', 'radio-trei')
        Stations.objects.filter(slug='radio-doi').update(
            description='Un post de radio creștin.\r\nDe 20 de ani.', description_link='https://exemplu.test/dona',
            description_action_title='Donează', rss_feed='https://exemplu.test/feed', facebook_page_id='radiodoi',
            phone='0264 123 456')
        with patch(EMAILS):
            self.onboard(agreement)
        self.unu, self.doi, self.trei = (self.agreement.owner.stations.get(slug=slug)
                                         for slug in ('radio-unu', 'radio-doi', 'radio-trei'))

    def standing(self, station) -> dict:
        """The review's fields as they come filled in."""
        return answers.station_values(self.agreement, station)

    def answers_count(self) -> int:
        return AgreementAnswer.objects.filter(agreement=self.agreement).count()

    def test_the_review_comes_under_the_song_playing_with_the_progress_across_the_stations(self):
        html = self.client.get(page(self.doi.pk)).content.decode()
        self.assertIn('Check this station', html)
        # Under the song playing (the user: "move in difuzare si inceput above"), before the sections.
        self.assertLess(html.index('el-keyfacts'), html.index('el-next-first'))
        self.assertLess(html.index('Check this station'), html.index('id="ui-public"'))
        self.assertIn('0 of 3 stations checked', html)
        self.assertIn(f'href="{review(self.doi.pk)}"', html)
        self.assertNotIn('data-ui-open-now', html)
        self.client.post(review(self.unu.pk), self.standing(self.unu))
        self.assertContains(self.client.get(page(self.doi.pk)), '1 of 3 stations checked')
        # A station reviewed: none of it.
        self.assertNotContains(self.client.get(page(self.unu.pk)), 'Check this station')

    def test_one_station_shows_no_progress(self):
        with patch(EMAILS):
            self.onboard(station_agreement('radio-singur', email='singur@exemplu.test'))
        station = self.agreement.owner.stations.get()
        html = self.client.get(page(station.pk)).content.decode()
        self.assertIn('Check this station', html)
        self.assertNotIn('station checked', html)
        self.assertNotIn('stations checked', html)

    def test_the_dialog_has_every_field_filled_in(self):
        response = self.client.get(review(self.doi.pk), **DIALOG)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('data-ui-frame', html)
        for name, value in (('name', 'Radio Doi'), ('website', 'https://exemplu.test'),
                            ('facebook', 'https://www.facebook.com/radiodoi'), ('phone', '0264 123 456'),
                            ('description_action_title', 'Donează'), ('description_link', 'https://exemplu.test/dona'),
                            ('rss_feed', 'https://exemplu.test/feed'), ('stream_url', self.doi.stream_url)):
            with self.subTest(name):
                self.assertRegex(html, rf'name="{name}"[^>]*value="{value}"')
        self.assertIn('Un post de radio creștin.', html)  # its text area
        for widget in ('Change the logo', 'Same number as the phone', 'name="public_email"', 'name="whatsapp"'):
            self.assertIn(widget, html)
        self.assertIn(f'hx-post="{review(self.doi.pk)}"', html)
        self.assertIn('enctype="multipart/form-data"', html)
        self.assertIn('I confirm the details', html)
        self.assertNotIn('_edit=1', html)

    def test_the_dialog_leaves_out_the_contacts_note_the_section_dialog_keeps_it(self):
        """The user, 2026-12-19: "this is not needed in the verification modal" ("The station's contacts" and "Leave a
        field empty and we show the owner's public contacts")."""
        note, label = 'Leave a field empty and we show the owner', 's contacts</span>'
        dialog = self.client.get(review(self.doi.pk), **DIALOG).content.decode()
        self.assertIn('name="public_email"', dialog)  # the contacts stay, without their label and note
        self.assertNotIn(note, dialog)
        self.assertNotIn(label, dialog)
        # Nor the note's row in its skeleton while it loads.
        self.assertEqual(len(review_skeleton().split()) + 1, len(station_skeleton(StationForm()).split()))
        section = self.client.get(reverse('admin:partners_partnerstation_section', args=(self.doi.pk, 'public')),
                                  **DIALOG).content.decode()
        self.assertIn(note, section)
        self.assertIn(label, section)
        self.assertContains(self.client.get(review(self.doi.pk)), note)  # the page without JavaScript keeps it

    def test_nothing_changed_confirms_the_review_without_an_answer(self):
        before = self.answers_count()
        with patch(EMAILS) as emails:
            response = self.client.post(review(self.doi.pk), self.standing(self.doi), **DIALOG)
        self.assertEqual((response.status_code, response['HX-Redirect']), (204, f'{page(self.doi.pk)}?checked=same'))
        recorded = StationReview.objects.get(station=self.doi)
        self.assertEqual((recorded.kind, recorded.agreement, recorded.email, recorded.ip),
                         (StationReviewKind.CONFIRMED, self.agreement, 'radio@exemplu.test', '127.0.0.1'))
        self.assertEqual(self.answers_count(), before)
        emails.assert_not_called()
        self.assertNotIn(self.doi, station_reviews.pending(self.agreement.owner))
        self.assertContains(self.client.get(f'{page(self.doi.pk)}?checked=same'), 'Thank you: the details are confirmed.')
        self.client.post(review(self.doi.pk), self.standing(self.doi), **DIALOG)  # once is enough
        self.assertEqual(StationReview.objects.filter(station=self.doi).count(), 1)

    def test_what_changed_is_saved_for_staffs_review_and_the_review_is_confirmed(self):
        values = {**self.standing(self.doi), 'name': 'Radio Doi FM', 'description': 'Muzică și cuvânt.',
                  'description_action_title': 'Sprijină-ne', 'rss_feed': 'exemplu.test/podcast'}
        with patch(EMAILS) as emails, self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(review(self.doi.pk), values, **DIALOG)
        self.assertEqual(response.status_code, 204)
        emails.assert_called_once()
        self.assertEqual(StationReview.objects.get(station=self.doi).kind, StationReviewKind.CONFIRMED)
        self.agreement.refresh_from_db()
        self.assertTrue(self.agreement.to_review)
        answer = self.agreement.latest_answer
        row = answer.stations.get(station=self.doi)
        self.assertEqual((row.name, row.description, row.description_action_title, row.rss_feed),
                         ('Radio Doi FM', 'Muzică și cuvânt.', 'Sprijină-ne', 'https://exemplu.test/podcast'))
        keys = {change.key for change in agreement_changes.changes(answer)}
        self.assertEqual(keys, {f'{self.doi.pk}:{name}' for name in
                                ('name', 'description', 'description_action_title', 'rss_feed')})
        self.doi.refresh_from_db()
        self.assertEqual(self.doi.title, 'Radio Doi')  # unchanged until staff apply it
        agreement_changes.apply(answer, keys, None)
        self.doi.refresh_from_db()
        self.assertEqual((self.doi.title, self.doi.description, self.doi.description_action_title, self.doi.rss_feed),
                         ('Radio Doi FM', 'Muzică și cuvânt.', 'Sprijină-ne', 'https://exemplu.test/podcast'))

    def test_its_problems_stay_in_the_dialog(self):
        values = {**self.standing(self.doi), 'name': '', 'description_link': '', 'phone': 'abc'}
        response = self.client.post(review(self.doi.pk), values, **DIALOG)
        self.assertEqual(response.status_code, 422)
        self.assertContains(response, 'data-ui-frame', status_code=422)
        self.assertContains(response, 'Fill in this field.', status_code=422)
        self.assertContains(response, 'Check the phone number', status_code=422)
        self.assertContains(response, 'Add the link the button opens.', status_code=422)
        self.assertFalse(StationReview.objects.filter(station=self.doi).exists())

    def test_without_javascript_the_review_is_a_page(self):
        response = self.client.get(review(self.doi.pk))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="description"')
        self.assertContains(response, 'I confirm the details')
        # RADIO-046: the station is checked; its page says so, with the next one to check.
        self.assertRedirects(self.client.post(review(self.doi.pk), self.standing(self.doi)),
                             f'{page(self.doi.pk)}?checked=same', fetch_redirect_response=False)

    def test_another_partners_station_is_not_found(self):
        other = station_agreement('radio-altul', email='altul@exemplu.test').owner.stations.get()
        self.assertEqual(self.client.get(review(other.pk), **DIALOG).status_code, 404)
        self.assertEqual(self.client.post(review(other.pk), self.standing(self.doi), **DIALOG).status_code, 404)


class StationReviewOnlyFromItsButtonTests(PortalTestCase):
    """The review never opens by itself (the user, 2026-12-12: "don't open the verifica datele modal")."""

    def setUp(self):
        super().setUp()
        with patch(EMAILS):
            self.onboard(station_agreement('radio-unu', 'radio-doi'))
        self.unu, self.doi = (self.agreement.owner.stations.get(slug=slug) for slug in ('radio-unu', 'radio-doi'))

    def confirm(self, station):
        self.client.post(review(station.pk), answers.station_values(self.agreement, station))

    def test_the_page_shows_the_review_without_opening_it(self):
        html = self.client.get(page(self.doi.pk)).content.decode()
        self.assertIn('Check this station', html)
        self.assertNotIn('data-ui-open-now', html)
        self.assertNotIn('data-ui-open-now', self.client.get(f'{page(self.doi.pk)}?review=1').content.decode())
        # The song playing first, then the review across the page, before the sections' columns.
        self.assertLess(html.index('class="el-keyfacts"'), html.index('class="el-next-first"'))
        self.assertLess(html.index('class="el-next-first"'), html.index('class="el-record-cols"'))
        self.confirm(self.doi)
        self.assertNotIn('Check this station', self.client.get(page(self.doi.pk)).content.decode())

    def test_my_stations_rows_open_the_station_page(self):
        self.confirm(self.unu)
        html = self.client.get(reverse('admin:partners_partnerstation_changelist')).content.decode()
        self.assertIn(f'href="{page(self.doi.pk)}"', html)
        self.assertIn(f'href="{page(self.unu.pk)}"', html)
        self.assertNotIn('?review=1', html)
