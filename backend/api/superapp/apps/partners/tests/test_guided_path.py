"""A new station owner's guided path after sign-up (views/guide.py, views/announcements.py; the user, 2026-12-19, on
RADIO-040): My stations and Home as a checklist, "Next station →" in the guide's order after each review, one
progress count everywhere, the last station leading Home and on to Announcements, whose explainer opens by itself
once per partner."""
from unittest.mock import patch

from django.urls import reverse

from superapp.apps.radio_crestin.models import Stations

from ..models import PartnerAccount
from ..services import answers, station_reviews
from .helpers import PortalTestCase, producer_agreement, station_agreement
from .test_portal import EMAILS

MY_STATIONS = 'admin:partners_partnerstation_changelist'
ANNOUNCEMENTS = 'admin:partners_partnerannouncement_changelist'
EXPLAINER = 'admin:partners_announcements_explained'
DIALOG = {'HTTP_X_UI_CONTAINER': 'dialog', 'HTTP_HX_REQUEST': 'true'}


def page(station_id) -> str:
    return reverse('admin:partners_partnerstation_change', args=(station_id,))


def review(station_id) -> str:
    return reverse('admin:partners_partnerstation_confirm', args=(station_id,))


class GuidedPathTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        agreement = station_agreement('radio-unu', 'radio-doi', 'radio-trei')
        # The guide's order is the stations' order, not their names': Trei first, then Unu, then Doi.
        for slug, order in (('radio-trei', 0.0), ('radio-unu', 1.0), ('radio-doi', 2.0)):
            Stations.objects.filter(slug=slug).update(station_order=order)
        with patch(EMAILS):
            self.onboard(agreement)
        self.unu, self.doi, self.trei = (self.agreement.owner.stations.get(slug=slug)
                                         for slug in ('radio-unu', 'radio-doi', 'radio-trei'))

    def confirm(self, station, **changes):
        values = {**answers.station_values(self.agreement, station), **changes}
        with patch(EMAILS):
            return self.client.post(review(station.pk), values)

    # 1. My stations, a checklist ------------------------------------------------------------------------------------

    def test_my_stations_is_a_checklist_until_every_station_is_checked(self):
        html = self.client.get(reverse(MY_STATIONS)).content.decode()
        self.assertIn('One more step: check your 3 stations', html)
        self.assertIn('0 of 3 stations checked', html)
        self.assertIn('Start with Radio Trei', html)
        # Its button and each row open the station's page; the next one's row is the primary one.
        self.assertIn(f'class="el-btn el-btn-primary partner-guide-next" href="{page(self.trei.pk)}"', html)
        for station in (self.unu, self.doi, self.trei):
            self.assertIn(f'href="{page(station.pk)}"', html)
        self.assertLess(html.index('Radio Trei'), html.index('Radio Unu'))
        self.assertLess(html.index('Radio Unu'), html.index('Radio Doi'))
        # No tabs, filters or statistics columns yet; "Add a station" stays.
        for hidden in ('With unopened reviews', 'Peak, 7 days', 'Uptime, 7 days'):
            self.assertNotIn(hidden, html)
        self.assertIn('The filters and the statistics columns appear once every station is checked.', html)
        self.assertIn(reverse('admin:partners_new_station'), html)

        self.confirm(self.trei)
        html = self.client.get(reverse(MY_STATIONS)).content.decode()
        self.assertIn('2 stations left to check', html)
        self.assertIn('1 of 3 stations checked', html)
        self.assertIn('Next station: Radio Unu', html)

        self.confirm(self.unu)
        self.confirm(self.doi)
        html = self.client.get(reverse(MY_STATIONS)).content.decode()
        self.assertNotIn('partner-guide', html)
        self.assertIn('With unopened reviews', html)
        self.assertIn('Peak, 7 days', html)

    def test_a_stations_state_sits_under_its_name(self):
        self.confirm(self.trei)
        html = self.client.get(reverse(MY_STATIONS)).content.decode()
        row = html[html.index('Radio Unu</b>'):]
        self.assertLess(row.index('Radio Unu</b>'), row.index('To check'))
        # The list, once every station is checked: a station's pills come after its name, on their own line.
        self.confirm(self.unu)
        self.confirm(self.doi)
        Stations.objects.filter(pk=self.unu.pk).update(platforms=[])
        html = self.client.get(reverse(MY_STATIONS)).content.decode()
        self.assertIn('<span>Radio Unu</span><span class="flex flex-wrap gap-1">', html)

    # 2. „Confirm datele”, then the next station -------------------------------------------------------------------

    def test_each_review_leads_to_the_next_station_in_the_guides_order(self):
        response = self.confirm(self.trei)
        self.assertRedirects(response, f'{page(self.trei.pk)}?checked=same', fetch_redirect_response=False)
        html = self.client.get(f'{page(self.trei.pk)}?checked=same').content.decode()
        self.assertIn('Radio Trei is checked', html)
        self.assertIn('Thank you: the details are confirmed.', html)
        self.assertIn('1 of 3 stations checked', html)
        self.assertIn('Next station: Radio Unu', html)
        self.assertIn(f'href="{page(self.unu.pk)}"', html)

        response = self.confirm(self.unu, name='Radio Unu FM')  # a change: sent for approval
        self.assertRedirects(response, f'{page(self.unu.pk)}?checked=changed', fetch_redirect_response=False)
        html = self.client.get(f'{page(self.unu.pk)}?checked=changed').content.decode()
        self.assertIn('We received your changes and will approve them soon.', html)
        self.assertIn('2 of 3 stations checked', html)
        self.assertIn('Next station: Radio Doi', html)

    def test_the_last_review_leads_home_and_on_to_announcements(self):
        self.confirm(self.trei)
        self.confirm(self.unu)
        response = self.confirm(self.doi)
        home = f"{reverse('admin:index')}?checked=all"
        self.assertRedirects(response, home, fetch_redirect_response=False)
        html = self.client.get(home).content.decode()
        self.assertIn('All 3 of your stations are checked', html)
        self.assertIn(f'href="{reverse(ANNOUNCEMENTS)}"', html)
        self.assertIn('Go to Announcements', html)
        # Home itself, without the address's note, is the statistics.
        self.assertNotIn('Go to Announcements', self.client.get(reverse('admin:index')).content.decode())

    def test_a_review_in_the_dialog_goes_on_the_same_way(self):
        values = answers.station_values(self.agreement, self.trei)
        with patch(EMAILS):
            response = self.client.post(review(self.trei.pk), values, **DIALOG)
        self.assertIn(f'{page(self.trei.pk)}?checked=same', response.headers.get('HX-Redirect', '')
                      + response.headers.get('HX-Location', ''))

    def test_a_station_checked_again_just_goes_back_to_its_page(self):
        self.confirm(self.trei)
        response = self.confirm(self.trei)
        self.assertRedirects(response, page(self.trei.pk), fetch_redirect_response=False)
        # The note comes only from a review, and only once the station is checked.
        self.assertNotIn('Radio Unu is checked', self.client.get(f'{page(self.unu.pk)}?checked=same').content.decode())

    # 3. One progress count everywhere -----------------------------------------------------------------------------

    def test_the_station_page_my_stations_and_home_say_the_same_progress(self):
        self.confirm(self.trei)
        words = '1 of 3 stations checked'
        self.assertEqual(station_reviews.progress_words(1, 3), words)
        for url in (page(self.unu.pk), reverse(MY_STATIONS), reverse('admin:index')):
            html = self.client.get(url).content.decode()
            self.assertIn(words, html, url)
            self.assertNotIn('waiting for your review', html, url)

    # 4. Home for a new partner ------------------------------------------------------------------------------------

    def test_home_welcomes_a_new_partner_with_its_first_steps_instead_of_empty_statistics(self):
        html = self.client.get(reverse('admin:index')).content.decode()
        self.assertIn('Welcome', html)
        self.assertIn('First steps', html)
        self.assertIn('0 of 3 stations checked', html)
        self.assertIn('Start with Radio Trei', html)
        self.assertNotIn('All your stations (3)', html)
        for station in (self.unu, self.doi, self.trei):
            self.confirm(station)
        html = self.client.get(reverse('admin:index')).content.decode()
        self.assertNotIn('First steps', html)
        self.assertIn('All your stations (3)', html)


class AnnouncementsExplainerTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        with patch(EMAILS):
            self.login = self.onboard(station_agreement('radio-unu'))

    def test_it_opens_by_itself_once_per_partner_and_from_its_button_after(self):
        explainer = reverse(EXPLAINER)
        html = self.client.get(reverse(ANNOUNCEMENTS)).content.decode()
        self.assertIn(f'href="{explainer}"', html)
        self.assertIn('data-ui-open-now', html)
        # The list alone doesn't count as seen: the explainer does.
        self.assertIn('data-ui-open-now', self.client.get(reverse(ANNOUNCEMENTS)).content.decode())
        dialog = self.client.get(explainer, **DIALOG)
        self.assertContains(dialog, 'data-ui-frame')
        self.assertIsNotNone(PartnerAccount.objects.get(pk=self.login.pk).announcements_explained_at)
        html = self.client.get(reverse(ANNOUNCEMENTS)).content.decode()
        self.assertIn(f'href="{explainer}"', html)  # still there, to open it again
        self.assertNotIn('data-ui-open-now', html)
        self.assertContains(self.client.get(explainer, **DIALOG), 'Where your announcements appear')

    def test_it_says_where_announcements_show_and_previews_one_as_listeners_see_it(self):
        html = self.client.get(reverse(EXPLAINER), **DIALOG).content.decode()
        self.assertIn('On radiocrestin.ro', html)
        self.assertIn('In the Radio Creștin app', html)
        self.assertIn('Radio Unu', html)  # the station's sheet: "De la Radio Unu"
        self.assertIn('Anunțuri ale postului', html)  # the website's own heading
        self.assertEqual(html.count('class="pa-card"'), 1)  # one sample, as on the website
        self.assertIn('class="partner-ann-shot"', html)  # drawn as a screenshot of the station's page
        self.assertIn('radiocrestin.ro/radio-unu/', html)  # its address bar
        self.assertNotIn('partner-ann-app', html)
        self.assertIn('Christmas concert, live', html)  # an example until the partner writes one
        # Opened directly: a page.
        self.assertContains(self.client.get(reverse(EXPLAINER)), 'Go to Announcements')

    def test_the_preview_shows_the_partners_own_newest_announcement(self):
        from superapp.apps.radio_crestin.models import Announcement

        Announcement.objects.create(owner=self.agreement.owner, title='Seară de rugăciune', slug='seara-test',
                                    body_markdown='Vineri la **20:00**.', action_label='Ascultă')
        html = self.client.get(reverse(EXPLAINER), **DIALOG).content.decode()
        self.assertIn('Seară de rugăciune', html)
        self.assertIn('<strong>20:00</strong>', html)
        self.assertNotIn('Christmas concert, live', html)

    def test_only_station_owners_have_it(self):
        self.client.logout()
        with patch(EMAILS):
            self.onboard(producer_agreement())
        self.assertEqual(self.client.get(reverse(EXPLAINER)).status_code, 404)
