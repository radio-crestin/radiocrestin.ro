"""A partner's station page (station_sections.PartnerStationPage on partners' "My stations"): the header strip, then
Public details, Listening and Reviews, their own only, and its numbers in the right column (partners'
views/station_stats.py, loaded after the page); nothing of staff's (owner, agreement, metadata,
platforms, technical details, the uptime check's page). Synthetic partners only (partners' test helpers)."""
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from superapp.apps.partners.tests.helpers import PortalTestCase, station_agreement

from ..models import Reviews, StationsNowPlaying, StationsUptime


def page(station):
    return reverse('admin:partners_partnerstation_change', args=(station.pk,))


class PartnerStationPageTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        self.agreement = station_agreement('radio-unu')
        self.partner = self.ready_account(self.agreement).user
        self.station = self.agreement.owner.stations.get()
        self.other = station_agreement('radio-doi', email='doi@exemplu.test').owner.stations.get()
        self.station.latest_station_uptime = StationsUptime.objects.create(
            station=self.station, timestamp=timezone.now(), is_up=True, status_since=timezone.now(),
            raw_data={'source': 'ffmpeg_pod'})
        self.station.latest_station_now_playing = StationsNowPlaying.objects.create(
            station=self.station, timestamp=timezone.now(), listeners=17, raw_data={})
        self.station.save(update_fields=['latest_station_uptime', 'latest_station_now_playing'])
        Reviews.objects.create(station=self.station, stars=5, message='Ne place mult', verified=True,
                               ip_address='192.0.2.1')
        self.client.force_login(self.partner)

    def html(self):
        response = self.client.get(page(self.station))
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_its_sections_in_order(self):
        html = self.html()
        places = [html.index(f'>{title}</h2>') for title in ('Public details', 'Listening', 'Reviews')]
        self.assertEqual(places, sorted(places))
        rail = html[html.index('class="el-record-rail"'):]
        self.assertIn('id="ui-station-stats"', rail)  # the numbers are in the right column, not a section of their own
        self.assertEqual(html.count('>Statistics</h2>'), 1)
        self.assertIn('<dt>Your stream</dt>', html)  # its two streams, checked apart
        self.assertIn('<dt>Radio Creștin (HLS)</dt>', html)
        self.assertIn('Works', html)
        self.assertIn('Ne place mult', html)

    def test_only_its_own_fields(self):
        html = self.html()
        for staff_only in ('>Owner</h2>', '>Metadata</h2>', '>Platforms</h2>', '>Technical</h2>', 'Update link',
                           'View the uptime check', 'HLS playlists', 'Config version', 'Its streaming pod',
                           '/portal/radio_crestin/'):
            with self.subTest(staff_only=staff_only):
                self.assertNotIn(staff_only, html)

    def test_its_links_go_to_its_reviews_its_numbers_and_its_sections_dialogs(self):
        html = self.html()
        self.assertIn(f"{reverse('admin:partners_partnerreview_changelist')}?station={self.station.pk}", html)
        numbers = self.client.get(reverse('admin:partners_partnerstation_stats', args=(self.station.pk,)),
                                  HTTP_HX_REQUEST='true').content.decode()
        self.assertIn(f'station={self.station.pk}', numbers)  # "View all": the home, this station
        self.assertIn(reverse('admin:index') + '?start=', numbers)
        # No whole form (the user, 2026-12-12: "remove the button modifica datele"): each section's pencil opens only
        # its fields, in a dialog.
        self.assertNotIn('_edit=1', html)
        self.assertNotIn('Change details', html)
        for key in ('public', 'listening'):
            pencil = html[html.index(f'href="{reverse("admin:partners_partnerstation_section", args=(self.station.pk, key))}"'):][:120]
            self.assertIn('data-ui-dialog', pencil)

    def test_public_details_shows_every_field_its_pencil_changes_and_the_header_no_site(self):
        # The user, 2026-12-12: "each section should display all the data the partner has access [to]"; the site
        # "should be displayed below", not under the name.
        html = self.html()
        public = html[html.index('id="ui-public"'):html.index('id="ui-listening"')]
        for label in ('Station&#x27;s name', 'Website', 'Email', 'Public phone', 'WhatsApp', 'Facebook page',
                      'Description button', 'RSS feed', 'Logo', 'Description'):
            with self.subTest(label):
                self.assertIn(f'<dt>{label}</dt>', public)
        self.assertIn('<span class="el-muted">—</span>', public)  # none yet: its button, its RSS feed
        self.assertIn('https://exemplu.test', public)
        head = html[html.index('id="ui-detail-head"'):html.index('</header>', html.index('id="ui-detail-head"'))]
        self.assertNotIn('el-facts', head)
        self.assertNotIn('https://exemplu.test', head)

    def test_the_header_shows_its_logo_and_the_tab_names_the_list(self):
        type(self.station).objects.filter(pk=self.station.pk).update(thumbnail_url='https://cdn.exemplu.test/unu.png')
        html = self.html()
        head = html[html.index('id="ui-detail-head"'):html.index('id="ui-public"')]
        self.assertIn('src="https://cdn.exemplu.test/unu.png"', head)
        self.assertRegex(html, r'<title>\s*Radio Unu \| My stations \| ')

    def test_another_partners_station_and_staff_get_nothing(self):
        self.assertEqual(self.client.get(page(self.other)).status_code, 404)
        staff = get_user_model().objects.create_superuser(email='echipa@exemplu.test', password='x')
        get_user_model().objects.filter(pk=staff.pk).update(email_verified=timezone.now())
        self.client.force_login(staff)
        self.assertEqual(self.client.get(page(self.station)).status_code, 403)

    def listening(self):
        html = self.html()
        return html[html.index('id="ui-listening"'):]

    def test_listening_links_the_player_only_while_its_pod_runs(self):
        self.assertIn('https://live.radiocrestin.ro/radio-unu/', self.listening())
        # Private, it has no live-streaming pod and the player there answers 404.
        type(self.station).objects.filter(pk=self.station.pk).update(is_public=False)
        self.assertNotIn('https://live.radiocrestin.ro/radio-unu/', self.listening())
