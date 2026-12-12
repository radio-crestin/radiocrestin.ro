"""A station's review (views/station_review.py; the lead, 2026-12-12): first on the station's page while the station
waits, with the progress across the owner's stations; a dialog with every detail the owner answers for and the way
to change each; „Datele sunt corecte” records it as before; `?review=1` (My stations' rows, Home's card) opens it at
once."""
from unittest.mock import patch

from django.urls import reverse

from superapp.apps.radio_crestin.models import Stations

from ..models import StationReview, StationReviewKind
from ..services import station_reviews
from .helpers import PortalTestCase, station_agreement
from .test_portal import DIALOG, EMAILS


def page(station_id) -> str:
    return reverse('admin:partners_partnerstation_change', args=(station_id,))


def review(station_id) -> str:
    return reverse('admin:partners_partnerstation_confirm', args=(station_id,))


def section(station_id, key) -> str:
    return reverse('admin:partners_partnerstation_section', args=(station_id, key))


class StationReviewDialogTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        with patch(EMAILS):
            self.onboard(station_agreement('radio-unu', 'radio-doi', 'radio-trei'))
        self.unu, self.doi, self.trei = (self.agreement.owner.stations.get(slug=slug)
                                         for slug in ('radio-unu', 'radio-doi', 'radio-trei'))
        Stations.objects.filter(pk=self.doi.pk).update(
            description='Un post de radio creștin.', description_link='https://exemplu.test/dona',
            description_action_title='Donează', rss_feed='https://exemplu.test/feed', facebook_page_id='radiodoi',
            phone='0264 123 456')

    def test_the_review_comes_first_on_the_page_with_the_progress_across_the_stations(self):
        html = self.client.get(page(self.doi.pk)).content.decode()
        self.assertIn('Check this station', html)
        # Right under the header, before the song playing and the sections.
        self.assertLess(html.index('el-next-first'), html.index('el-keyfacts'))
        self.assertLess(html.index('Check this station'), html.index('id="ui-public"'))
        self.assertIn('0 of 3 stations checked', html)
        self.assertIn(f'href="{review(self.doi.pk)}"', html)
        self.assertNotIn('data-ui-open-now', html)
        self.client.post(review(self.unu.pk))
        self.assertContains(self.client.get(page(self.doi.pk)), '1 of 3 stations checked')
        # A station reviewed: none of it.
        self.assertNotContains(self.client.get(page(self.unu.pk)), 'Check this station')

    def test_one_station_shows_no_progress(self):
        with patch(EMAILS):
            self.onboard(station_agreement('radio-singur', email='singur@exemplu.test'))
        station = self.agreement.owner.stations.get()
        html = self.client.get(page(station.pk)).content.decode()
        self.assertIn('Check this station', html)
        self.assertNotIn('stations checked', html)
        self.assertNotIn('station checked', html)

    def test_the_dialog_shows_every_detail_and_the_way_to_change_it(self):
        response = self.client.get(review(self.doi.pk), **DIALOG)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('data-ui-frame', html)
        for label in ("Station&#x27;s name", "Station&#x27;s logo", 'Website', 'Email', 'Public phone', 'WhatsApp',
                      'Facebook page', 'Description', 'Description button', 'RSS feed', 'Stream URL'):
            self.assertIn(f'<dt>{label}</dt>', html)
        for value in ('Radio Doi', 'https://exemplu.test', 'radio@exemplu.test', '0264 123 456',
                      'https://www.facebook.com/radiodoi', 'Un post de radio creștin.', 'Donează',
                      'https://exemplu.test/feed', self.doi.stream_url):
            self.assertIn(value, html)
        # Each changes in its section's dialog, the name alone; what we set, by email.
        for key in ('name', 'public', 'listening'):
            self.assertIn(f'href="{section(self.doi.pk, key)}" data-ui-dialog', html)
        self.assertIn('href="mailto:contact@radiocrestin.ro?subject=Changes%20for%20Radio%20Doi"', html)
        # „Modific datele”: the whole form, in the drawer; „Datele sunt corecte” posts here.
        self.assertIn(f'href="{page(self.doi.pk)}?_edit=1" data-ui-drawer', html)
        self.assertIn('I’ll change the details', html)
        self.assertIn(f'hx-post="{review(self.doi.pk)}"', html)
        self.assertIn('The details are correct', html)

    def test_the_details_are_correct_records_the_review_and_loads_the_page_again(self):
        response = self.client.post(review(self.doi.pk), **DIALOG)
        self.assertEqual((response.status_code, response['HX-Redirect']), (204, page(self.doi.pk)))
        recorded = StationReview.objects.get(station=self.doi)
        self.assertEqual((recorded.kind, recorded.agreement, recorded.email, recorded.ip),
                         (StationReviewKind.CONFIRMED, self.agreement, 'radio@exemplu.test', '127.0.0.1'))
        self.assertNotIn(self.doi, station_reviews.pending(self.agreement.owner))
        self.client.post(review(self.doi.pk), **DIALOG)  # once is enough
        self.assertEqual(StationReview.objects.filter(station=self.doi).count(), 1)

    def test_without_javascript_the_review_is_a_page(self):
        response = self.client.get(review(self.doi.pk))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<dt>Stream URL</dt>', html=False)
        self.assertContains(response, f'action="{review(self.doi.pk)}"')
        self.assertRedirects(self.client.post(review(self.doi.pk)), page(self.doi.pk), fetch_redirect_response=False)

    def test_another_partners_station_is_not_found(self):
        other = station_agreement('radio-altul', email='altul@exemplu.test').owner.stations.get()
        self.assertEqual(self.client.get(review(other.pk), **DIALOG).status_code, 404)

    def test_the_name_changes_alone_and_that_reviews_the_station(self):
        response = self.client.get(section(self.doi.pk, 'name'), **DIALOG)
        self.assertContains(response, 'name="name"')
        self.assertNotContains(response, 'name="website"')
        with patch(EMAILS):
            response = self.client.post(section(self.doi.pk, 'name'), {'name': 'Radio Doi FM'}, **DIALOG)
        self.assertEqual(response.status_code, 204)
        self.agreement.refresh_from_db()
        answered = self.agreement.latest_answer.stations.get(station_id=self.doi.pk)
        self.assertEqual((answered.name, answered.website), ('Radio Doi FM', 'https://exemplu.test'))
        self.assertEqual(StationReview.objects.get(station=self.doi).kind, StationReviewKind.SAVED)


class StationReviewAtOnceTests(PortalTestCase):
    """`?review=1`: the review opens with the page (containers.js data-ui-open-now) while the station waits."""

    def setUp(self):
        super().setUp()
        with patch(EMAILS):
            self.onboard(station_agreement('radio-unu', 'radio-doi'))
        self.unu, self.doi = (self.agreement.owner.stations.get(slug=slug) for slug in ('radio-unu', 'radio-doi'))

    def test_review_1_opens_the_review_while_the_station_waits(self):
        self.assertContains(self.client.get(f'{page(self.doi.pk)}?review=1'), 'data-ui-open-now="review"')
        self.client.post(review(self.doi.pk))
        html = self.client.get(f'{page(self.doi.pk)}?review=1').content.decode()
        self.assertNotIn('data-ui-open-now', html)
        self.assertNotIn('Check this station', html)

    def test_my_stations_rows_open_the_review_of_a_station_that_waits(self):
        self.client.post(review(self.unu.pk))
        html = self.client.get(reverse('admin:partners_partnerstation_changelist')).content.decode()
        self.assertIn(f'href="{page(self.doi.pk)}?review=1"', html)
        self.assertIn(f'href="{page(self.unu.pk)}"', html)
        self.assertNotIn(f'href="{page(self.unu.pk)}?review=1"', html)
