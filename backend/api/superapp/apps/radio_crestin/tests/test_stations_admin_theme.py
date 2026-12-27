"""The station admins on the dashboard theme: the stations directory (status badges, tabs, its cost), a station's
page (now playing, stream, playlist API, uptime, tables, actions by state), its edit form, and the lists of a
station's own records (uptime, history, setup), which lead to the Stations list and the station's page. Station 0 (Aripi Spre Cer in production) is one of them."""
import json
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from superapp.apps.admin_portal.ui.containers import section_slug
from superapp.apps.admin_portal.ui.notes import Note

from ..admin import station_display as show
from ..admin.stations import StationsAdmin
from ..models import (
    Artists, Reviews, Songs, StationGroups, StationKind, StationMetadataFetchCategories,
    StationPlaylistItems, Stations, StationsMetadataFetch, StationsNowPlaying, StationsNowPlayingHistory,
    StationOwner, StationStreams, StationsUptime, StationToStationGroup,
)
from .helpers import make_station

LIST = reverse('admin:radio_crestin_stations_changelist')
POD_REPORT = {'reason': 'ffmpeg producing segments', 'source': 'ffmpeg_pod'}
SKIPPED = [{'method': 'skipped', 'reason': 'check_uptime_disabled'}]


def change(model, pk, suffix=''):
    return reverse(f'admin:radio_crestin_{model._meta.model_name}_change', args=(pk,)) + suffix


def with_uptime(station, is_up=True, raw_data=None, latency_ms=120, at=None):
    station.latest_station_uptime = StationsUptime.objects.create(
        station=station, timestamp=at or timezone.now(), is_up=is_up, latency_ms=latency_ms,
        raw_data=POD_REPORT if raw_data is None else raw_data)
    station.save(update_fields=['latest_station_uptime'])
    return station


def with_song(station, name='Cântec nou', artist='Artist', started=None):
    song = Songs.objects.get_or_create(name=name, artist=Artists.objects.get_or_create(name=artist)[0],
                                       defaults={'thumbnail_url': 'https://example.com/cover.jpg'})[0] if name else None
    now_playing = StationsNowPlaying.objects.create(station=station, song=song, timestamp=timezone.now(),
                                                    listeners=12, raw_data={'raw_title': 'Artist - Cântec nou'})
    if started is not None:
        StationsNowPlaying.objects.filter(pk=now_playing.pk).update(timestamp=started)
    station.latest_station_now_playing = now_playing
    station.save(update_fields=['latest_station_now_playing'])
    return station


# Its own cache, emptied before a measured request: the sidebar's and the Overview's counts are cached, and a
# station saved between two requests clears them, so the dev server's shared Redis made query counts flaky.
@override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
                                       'LOCATION': 'stations-admin-theme'}})
class StationsThemeTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_superuser(email='admin@example.com', password='x')
        cls.zero = with_song(with_uptime(make_station('aripi-spre-cer', id=0,
                                                      thumbnail_url='https://example.com/logo.png')))
        cls.zero.title = 'Aripi Spre Cer'
        cls.zero.save(update_fields=['title'])
        cls.down = with_song(with_uptime(make_station('down-radio'), is_up=False,
                                         raw_data=[{'error': 'Connection refused'}]))
        cls.off = with_uptime(make_station('off-radio', disabled=True))
        cls.private = with_song(with_uptime(make_station('private-radio', is_public=False)))
        cls.unchecked = with_song(with_uptime(make_station('unchecked-radio', check_uptime=False), raw_data=SKIPPED))
        cls.stale = with_song(with_uptime(make_station('stale-radio')), started=timezone.now() - timedelta(hours=5))
        cls.silent = with_song(with_uptime(make_station('silent-radio')), name='')
        cls.quiet = with_song(with_uptime(make_station('quiet-radio'), at=timezone.now() - timedelta(minutes=30)))
        cls.playlist = with_uptime(make_station('playlist-station', station_type=StationKind.PLAYLIST,
                                                transcode_enabled=False))
        cls.group = StationGroups.objects.create(name='Muzică', slug='muzica')
        StationToStationGroup.objects.create(station=cls.zero, group=cls.group)

    def setUp(self):
        self.client.force_login(self.admin)

    def queries(self, url):
        """The queries of a request after a first one (per-process caches warm) with the cache emptied."""
        self.client.get(url)
        cache.clear()
        with CaptureQueriesContext(connection) as captured:
            self.client.get(url)
        return captured

    def pks(self, response):
        return {row.pk for row in response.context['cl'].result_list}


class StationsListTests(StationsThemeTestCase):
    def test_the_directory_shows_logo_name_and_one_status_in_words(self):
        response = self.client.get(LIST)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'src="https://example.com/logo.png"')
        self.assertContains(response, change(Stations, 0))
        for words in ('Live', 'Down', 'Not reporting', 'Disabled', 'Private', 'Not checked'):
            self.assertContains(response, f'>{words}</span>')
        self.assertContains(response, 'Cântec nou — Artist')
        self.assertContains(response, 'Muzică')
        self.assertContains(response, 'Search by name, slug, website or email')

    def test_the_status_of_each_station(self):
        statuses = {s.slug: show.station_status(s)[0] for s in Stations.objects.select_related('latest_station_uptime')}
        self.assertEqual(statuses['aripi-spre-cer'], show.LIVE)
        self.assertEqual(statuses['down-radio'], show.DOWN)
        self.assertEqual(statuses['off-radio'], show.DISABLED)
        self.assertEqual(statuses['private-radio'], show.PRIVATE)
        self.assertEqual(statuses['unchecked-radio'], show.UNCHECKED)
        self.assertEqual(statuses['quiet-radio'], show.NOT_REPORTING)  # no uptime report for 30 minutes

    def test_the_tabs_ask_the_real_questions(self):
        expected = {
            'live': {0, self.stale.pk, self.silent.pk, self.playlist.pk},
            'attention': {self.down.pk, self.stale.pk, self.quiet.pk},  # the Overview's "View more"
            'down': {self.down.pk},
            'stale': {self.stale.pk, self.silent.pk},
            'disabled': {self.off.pk},
            'private': {self.private.pk},
            'playlists': {self.playlist.pk},
        }
        for view, pks in expected.items():
            with self.subTest(view=view):
                response = self.client.get(f'{LIST}?view={view}')
                self.assertEqual(response.status_code, 200)
                self.assertEqual(self.pks(response), pks)

    def test_the_rebuild_is_in_the_header_menu(self):
        self.assertContains(self.client.get(LIST), reverse('admin:radio_crestin_stations_rebuild_website'))

    def test_the_list_costs_the_same_however_many_stations(self):
        few = len(self.queries(LIST))
        for index in range(12):
            station = with_song(with_uptime(make_station(f'more-{index}')))
            StationToStationGroup.objects.create(station=station, group=self.group)
        self.assertEqual(len(self.queries(LIST)), few)
        self.assertLessEqual(few, 30)

    def test_the_row_menu_of_station_0_has_its_actions(self):
        response = self.client.get(reverse('admin:radio_crestin_stations_row_menu', args=(0,)))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse('admin:radio_crestin_stations_scrape_single_station_sync', args=(0,)))
        self.assertContains(response, 'Scrape now')


class StationPageTests(StationsThemeTestCase):
    def test_station_0_has_its_page(self):
        response = self.client.get(change(Stations, 0))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Aripi Spre Cer')
        self.assertContains(response, 'el-pill el-p-ok">Live')
        # The header: the song playing, its cover, when it started, its listeners.
        self.assertContains(response, 'Cântec nou')
        self.assertContains(response, 'src="https://example.com/cover.jpg"')
        self.assertContains(response, 'Started')
        self.assertContains(response, 'Listeners now')
        # Listening: the HLS playlists and the player (live transcoding is on), who checked it.
        self.assertContains(response, '/aripi-spre-cer/master.m3u8')
        self.assertContains(response, 'https://live.radiocrestin.ro/aripi-spre-cer/')
        self.assertContains(response, 'Its streaming pod')
        for title in ('Metadata scrapers', 'Streams', 'History', 'Groups'):
            self.assertContains(response, f'>{title}</h3>')
        self.assertContains(response, 'All platforms')  # "Shows on" of station 0, not "-"
        # The tables come from the lists; the page builds no inline forms.
        self.assertNotIn('station_streams-TOTAL_FORMS', response.content.decode())

    def test_the_sections_come_in_the_order_staff_look_for_things(self):
        html = self.client.get(change(Stations, 0)).content.decode()
        # Who owns it second (the user, 2026-12-19, didn't find it under Public details).
        titles = ('Station', 'Owner', 'Listening', 'Public details', 'Metadata', 'Platforms', 'Reviews', 'Technical',
                  'Recent activity')
        places = [html.index(f'>{title}</h2>') for title in titles]
        self.assertEqual(places, sorted(places))
        self.assertIn('class="el-dl', html)  # labels on the left, values on the right
        self.assertNotIn('el-rail-details', html)  # no second "Details" in the rail

    def test_the_header_shows_the_logo_and_the_tab_names_the_list(self):
        html = self.client.get(change(Stations, 0)).content.decode()
        head = html[html.index('id="ui-detail-head"'):html.index('id="ui-station"')]
        self.assertIn('src="https://example.com/logo.png"', head)
        self.assertRegex(html, r'<title>\s*Aripi Spre Cer \| Stations \| ')

    def test_the_header_repeats_no_section_row(self):
        html = self.client.get(change(Stations, 0)).content.decode()
        head = html[html.index('id="ui-detail-head"'):html.index('id="ui-station"')]
        self.assertNotIn('class="el-facts"', head)  # the type is the Station section's, the ID the Technical's
        station = html[html.index('id="ui-station"'):html.index('id="ui-listening"')]
        self.assertRegex(station, r'Type</dt>\s*<dd>Radio')

    def test_the_header_says_since_when_and_nothing_is_said_twice(self):
        Stations.objects.filter(pk=0).update(title='Aripi Spre Cer')
        StationsUptime.objects.filter(pk=self.zero.latest_station_uptime_id).update(
            status_since=timezone.now() - timedelta(hours=3))
        html = self.client.get(change(Stations, 0)).content.decode()
        self.assertIn('Live for 3 h', html)
        self.assertEqual(html.count('Listeners now'), 1)
        self.assertNotIn('>Now playing</h2>', html)  # the header's, not a section's

    def test_a_disabled_private_station_says_both_in_the_header_and_nothing_plays(self):
        Stations.objects.filter(pk=self.off.pk).update(is_public=False)
        html = self.client.get(change(Stations, self.off.pk)).content.decode()
        head = html[html.index('id="ui-detail-head"'):html.index('id="ui-station"')]
        self.assertIn('>Disabled</span>', head)
        self.assertIn('>Private</span>', head)
        self.assertNotIn('Listeners now', head)  # its last report is old: Metadata has it
        private = self.client.get(change(Stations, self.private.pk)).content.decode()
        self.assertEqual(private[:private.index('id="ui-station"')].count('>Private</span>'), 1)  # the state

    def test_the_sections_say_every_setting_both_ways(self):
        html = self.client.get(change(Stations, self.off.pk)).content.decode()
        listening = html[html.index('id="ui-listening"'):html.index('id="ui-public"')]
        self.assertRegex(listening, r'Uptime checks</dt>\s*<dd[^>]*>\s*On')
        platforms = html[html.index('id="ui-platforms"'):html.index('id="ui-reviews"')]
        self.assertRegex(platforms, r'Enabled</dt>\s*<dd[^>]*>\s*No')
        self.assertIn('The apps and the website leave it out.', platforms)
        live = self.client.get(change(Stations, 0)).content.decode()
        self.assertRegex(live[live.index('id="ui-platforms"'):], r'Enabled</dt>\s*<dd[^>]*>\s*Yes')

    # Each fieldset's fields as its section's row labels (the page's words), and which rows the page reads them in.
    FIELD_ROWS = {
        'Station': ('Title', 'Type', 'Apps refresh it every'),
        'Listening': ('Stream URL', 'Live transcoding', 'Audio gain', 'Uptime checks'),
        'Public details': ('Website', 'Email', 'Public phone', 'WhatsApp', 'Facebook page', 'Description button',
                           'Description link', 'RSS feed', 'Feature the latest post', 'Logo', 'Logo URL',
                           'Description'),
        'Owner': ('Owner',),
        'Metadata': ('Song changes detected by', 'Scraped every', 'Title offset'),
        'Platforms': ('Enabled', 'Visibility', 'Shows on', 'Order'),
        'Technical': ('Slug', 'Latest uptime check', 'Latest now playing'),
    }

    def test_every_field_of_the_form_is_a_row_of_its_section_even_empty(self):
        """Nothing is visible or editable only through "Edit station": each fieldset's section reads all its fields
        (an empty one "—"), so its pencil edits what it shows."""
        Stations.objects.filter(pk=self.playlist.pk).update(website='', description='', rss_feed='', thumbnail_url='',
                                                            description_link='', description_action_title='')
        html = self.client.get(change(Stations, self.playlist.pk)).content.decode()
        keys = {'Station': 'station', 'Listening': 'listening', 'Public details': 'public', 'Owner': 'owner',
                'Metadata': 'metadata', 'Platforms': 'platforms', 'Technical': 'technical'}
        for title, labels in self.FIELD_ROWS.items():
            start = html.index(f'id="ui-{keys[title]}"')
            section = html[start:html.index('</section>', start)]
            for label in labels:
                with self.subTest(section=title, label=label):
                    self.assertIn(f'<dt>{label}</dt>', section)
        public = html[html.index('id="ui-public"'):]
        self.assertRegex(public, r'RSS feed</dt>\s*<dd><span class="el-muted">—</span>')
        fieldsets = {str(name): options['fields'] for name, options in StationsAdmin.fieldsets}
        read_in_hints = {'id3_metadata_delay_offset_auto', 'id3_metadata_delay_offset_measured_at',  # Title offset's
                         'visible_to_devices', 'allowed_platforms', 'platforms_display',  # Visibility, Shows on
                         'update_page_display'}  # Owner's link, for who sees agreements
        for title, fields in fieldsets.items():
            with self.subTest(fieldset=title):
                self.assertIn(title, self.FIELD_ROWS)
                self.assertGreaterEqual(len(self.FIELD_ROWS[title]), len(set(fields) - read_in_hints))

    def test_the_whole_form_is_in_the_menu_with_its_key_not_a_header_button(self):
        header = self.client.get(change(Stations, 0)).context['ui_header_actions']
        self.assertNotIn('Edit station', [str(action.label) for action in header.buttons])
        edits = [action for section in header.menu for action in section.actions if str(action.label) == 'Edit station']
        self.assertEqual(len(edits), 1)
        edit = edits[0]
        self.assertEqual(edit.shortcut, 'E')
        self.assertTrue(edit.url.endswith('?_edit=1'))

    def test_a_disabled_stations_header_offers_no_player(self):
        """Its pod is gone: live.radiocrestin.ro/<slug>/ answered 404 (radio-speranta, disabled with live
        transcoding left on)."""
        Stations.objects.filter(pk=self.off.pk).update(transcode_enabled=True)
        response = self.client.get(change(Stations, self.off.pk))
        header = response.context['ui_header_actions']
        self.assertEqual(str(header.buttons[0].label), 'Scrape now')  # the header keeps it, disabled with its reason
        labels = [str(action.label) for section in header.menu for action in section.actions]
        self.assertNotIn('Open player', [str(action.label) for action in header.buttons] + labels)
        self.assertNotIn('Open HLS playlist', labels)
        self.assertNotContains(response, 'https://live.radiocrestin.ro/off-radio/')

    def test_each_section_edits_its_own_fields_in_a_dialog(self):
        html = self.client.get(change(Stations, 0)).content.decode()
        for name in ('Station', 'Listening', 'Public details', 'Owner', 'Metadata', 'Platforms', 'Technical'):
            with self.subTest(name=name):
                url = change(Stations, 0, f'?_fieldset={section_slug(name)}')
                self.assertIn(f'href="{url}" data-ui-dialog', html)

    def test_an_empty_contact_is_the_owners_else_a_muted_dash(self):
        owner = StationOwner.objects.create(name='Asociația Exemplu', email='a@exemplu.test',
                                            public_email='public@exemplu.test')
        Stations.objects.filter(pk=self.private.pk).update(owner=owner, email='', phone='')
        html = self.client.get(change(Stations, self.private.pk)).content.decode()
        public = html[html.index('id="ui-public"'):html.index('id="ui-metadata"')]
        self.assertIn('public@exemplu.test', public)
        self.assertIn("The owner&#x27;s: the station has none of its own", public)
        self.assertIn('<span class="el-muted">—</span>', public)  # no phone, its own or the owner's

    def test_a_long_description_folds_after_four_lines(self):
        Stations.objects.filter(pk=0).update(description='Cuvinte despre stație. ' * 40)
        html = self.client.get(change(Stations, 0)).content.decode()
        self.assertIn("'line-clamp-4': !more", html)
        self.assertIn('Show more', html)

    def test_technical_details_are_shown(self):
        html = self.client.get(change(Stations, 0)).content.decode()
        technical = html[html.index('id="ui-technical"'):]
        self.assertNotIn('<details', technical.split('</section>', 1)[0])  # the lead: "Tehnic" expanded
        self.assertIn('aripi-spre-cer', technical)
        self.assertIn('Config version', technical)

    def test_reviews_say_the_rating_how_many_and_the_newest(self):
        for number, (stars, message, verified) in enumerate(
                [(5, 'Frumos', True), (4, 'Cel mai nou mesaj', True), (1, 'Neverificat', False)]):
            Reviews.objects.create(station=self.zero, stars=stars, message=message, verified=verified,
                                   ip_address=f'192.0.2.{number + 1}')
        html = self.client.get(change(Stations, 0)).content.decode()
        reviews = html[html.index('id="ui-reviews"'):html.index('id="ui-technical"')]
        self.assertIn('4.5', reviews)
        self.assertIn('2 reviews', reviews)
        self.assertIn('Cel mai nou mesaj', reviews)
        self.assertIn(reverse('admin:radio_crestin_reviews_changelist') + '?station__id__exact=0', reviews)
        self.assertNotIn('Neverificat', reviews)

    def test_a_station_without_reviews_says_so(self):
        reviews = self.client.get(change(Stations, 0)).content.decode()
        self.assertIn('No reviews yet.', reviews[reviews.index('id="ui-reviews"'):])

    def test_actions_follow_the_state(self):
        response = self.client.get(change(Stations, 0))
        scrape = reverse('admin:radio_crestin_stations_scrape_single_station_sync', args=(0,))
        self.assertContains(response, scrape)
        self.assertContains(response, 'Open player')
        self.assertContains(response, 'Edit station')
        self.assertNotContains(response, 'New playlist API key')

        disabled = self.client.get(change(Stations, self.off.pk)).content.decode()
        self.assertIn('The station is disabled.', disabled)
        self.assertNotIn('Scrape in the background', disabled)

        playlist = self.client.get(change(Stations, self.playlist.pk)).content.decode()
        self.assertNotIn('Open player', playlist)  # no live transcoding
        self.assertIn('New playlist API key', playlist)

    def test_listening_links_the_player_only_where_a_pod_runs(self):
        """The stream controller runs pods for the public list's stations only: a disabled or private station's
        player and playlists answer 404 even with live transcoding on."""
        Stations.objects.filter(pk=self.off.pk).update(transcode_enabled=True)
        for station, why in ((self.off, 'The station is disabled.'),
                             (self.private, 'The station is private: the pods run for public stations only.')):
            with self.subTest(station=station.slug):
                html = self.client.get(change(Stations, station.pk)).content.decode()
                listening = html[html.index('id="ui-listening"'):html.index('id="ui-public"')]
                self.assertIn('On, without a pod', listening)
                self.assertIn(f'{why} No HLS playlists and no player.', listening)
                self.assertNotIn(f'https://live.radiocrestin.ro/{station.slug}/', listening)
                self.assertNotIn('master.m3u8', listening)
                self.assertNotIn('Open player', html)

    def test_a_playlist_station_shows_its_api_key_and_items(self):
        StationPlaylistItems.objects.create(station=self.playlist, url='https://example.com/a.mp3', title='Primul')
        self.playlist.refresh_from_db()
        response = self.client.get(change(Stations, self.playlist.pk))
        self.assertContains(response, self.playlist.playlist_api_key)
        self.assertContains(response, 'X-Api-Key: ' + self.playlist.playlist_api_key)
        self.assertContains(response, 'Primul')
        self.assertNotContains(response, 'user-select:all')  # no inline styles
        self.assertContains(response, '>Playlist items</h3>')

    def test_a_radio_without_items_has_no_playlist_table(self):
        self.assertNotContains(self.client.get(change(Stations, 0)), '>Playlist items</h3>')

    def test_a_down_station_says_why(self):
        response = self.client.get(change(Stations, self.down.pk))
        self.assertContains(response, 'el-pill el-p-bad">Down')
        self.assertContains(response, 'Connection refused')

    def test_a_stale_station_shows_its_last_report(self):
        response = self.client.get(change(Stations, self.stale.pk))
        self.assertContains(response, '>Stale<')
        self.assertContains(response, 'Last report')

    def test_the_page_costs_the_same_however_much_history(self):
        url = change(Stations, 0)
        now = timezone.now()

        def played(count, start):
            StationsNowPlayingHistory.objects.bulk_create([
                StationsNowPlayingHistory(station=self.zero, timestamp=now - timedelta(minutes=start + index))
                for index in range(count)
            ])

        played(25, 0)  # more than the table's 10 rows: it counts them
        few = len(self.queries(url))
        played(40, 10)
        self.assertEqual(len(self.queries(url)), few)


class StationActionsTests(StationsThemeTestCase):
    def test_scraping_station_0_while_disabled_runs_nothing(self):
        Stations.objects.filter(pk=0).update(disabled=True)
        url = reverse('admin:radio_crestin_stations_scrape_single_station_sync', args=(0,))
        with patch('superapp.apps.radio_crestin.admin.stations.StationsAdmin._execute_station_tasks') as tasks:
            response = self.client.post(url)
        self.assertRedirects(response, change(Stations, 0), fetch_redirect_response=False)
        tasks.assert_not_called()

    def test_a_new_playlist_api_key_asks_first(self):
        url = reverse('admin:radio_crestin_stations_new_playlist_api_key', args=(self.playlist.pk,))
        old = self.playlist.playlist_api_key
        self.assertEqual(self.client.get(url).status_code, 200)
        self.playlist.refresh_from_db()
        self.assertEqual(self.playlist.playlist_api_key, old)
        self.client.post(url)
        self.playlist.refresh_from_db()
        self.assertNotEqual(self.playlist.playlist_api_key, old)

    def test_only_playlist_stations_get_a_key(self):
        url = reverse('admin:radio_crestin_stations_new_playlist_api_key', args=(0,))
        self.client.post(url)
        self.zero.refresh_from_db()
        self.assertEqual(self.zero.playlist_api_key, '')


DIALOG = {'HTTP_X_UI_CONTAINER': 'dialog', 'HTTP_HX_REQUEST': 'true'}
DRAWER = {'HTTP_X_UI_CONTAINER': 'drawer', 'HTTP_HX_REQUEST': 'true'}


class SectionDialogTests(StationsThemeTestCase):
    """The user: "make that editing a page section to open it in a modal, not the panel from the right". A section's
    pencil opens its fields in the theme's dialog; saving closes it and that section (and the header) load again in
    place, with a toast; an error stays in it; without JavaScript the same address is a page."""

    def listening(self, suffix=''):
        return change(Stations, self.private.pk, f'?_fieldset={section_slug("Listening")}{suffix}')

    def test_each_pencil_opens_a_dialog(self):
        html = self.client.get(change(Stations, self.private.pk)).content.decode()
        self.assertIn(f'href="{self.listening()}" data-ui-dialog data-ui-size="md"', html)
        self.assertNotIn(f'href="{self.listening()}" data-ui-drawer', html)
        self.assertIn(change(Stations, self.private.pk, '?_edit=1'), html)  # all of it: "Edit station" in "…"

    def test_the_dialog_holds_only_that_sections_fields(self):
        response = self.client.get(self.listening(), **DIALOG)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('data-ui-frame', html)
        self.assertIn('Edit listening', html)
        self.assertIn('>Save<', html)
        for field in ('stream_url', 'transcode_enabled', 'audio_gain_db', 'check_uptime'):
            self.assertIn(f'name="{field}"', html)
        for field in ('title', 'website', 'owner', 'slug'):
            self.assertNotIn(f'name="{field}"', html)

    def test_saving_closes_it_and_the_page_shows_the_change_in_place_with_a_toast(self):
        response = self.client.post(self.listening(), {
            'stream_url': 'https://example.com/nou.mp3', 'transcode_enabled': 'on', 'audio_gain_db': '-3',
            'check_uptime': 'on'}, **DIALOG)
        self.assertEqual(response.status_code, 204)
        self.assertIn('ui:saved', json.loads(response['HX-Trigger']))
        # #ui-detail loads itself again on ui:saved (the sections and the header in it), no page load.
        page = self.client.get(change(Stations, self.private.pk), HTTP_HX_REQUEST='true', HTTP_HX_TARGET='ui-detail')
        self.assertContains(page, 'id="ui-listening"')
        self.assertContains(page, 'https://example.com/nou.mp3')
        self.assertContains(page, 'Changes saved')  # the toast, out of band
        self.private.refresh_from_db()
        self.assertEqual(self.private.stream_url, 'https://example.com/nou.mp3')

    def test_an_error_stays_in_the_dialog(self):
        response = self.client.post(self.listening(), {'stream_url': 'not an address', 'audio_gain_db': '0'},
                                    **DIALOG)
        self.assertEqual(response.status_code, 422)
        self.assertContains(response, 'data-ui-frame', status_code=422)
        self.assertContains(response, 'aria-invalid', status_code=422)

    def test_without_javascript_it_is_a_page_that_goes_back_to_the_station(self):
        self.assertEqual(self.client.get(self.listening()).status_code, 200)
        response = self.client.post(self.listening(), {
            'stream_url': self.private.stream_url, 'audio_gain_db': '0'})
        self.assertRedirects(response, change(Stations, self.private.pk), fetch_redirect_response=False)

    def test_platforms_and_every_section_open_in_their_dialog(self):
        # Platforms' devices picker is Django's autocomplete: the dialog loads its scripts (the frame's media).
        for name, _options in StationsAdmin.fieldsets:
            with self.subTest(section=str(name)):
                response = self.client.get(change(Stations, 0, f'?_fieldset={section_slug(name)}'), **DIALOG)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'data-ui-frame')
        platforms = self.client.get(change(Stations, 0, f'?_fieldset={section_slug("Platforms")}'), **DIALOG)
        self.assertContains(platforms, 'data-ui-media')
        self.assertContains(platforms, 'select2')

    def test_recent_activity_and_events_are_the_rails_end(self):
        html = self.client.get(change(Stations, 0)).content.decode()
        main = html[html.index('class="el-record-main"'):html.index('class="el-record-side"')]
        self.assertNotIn('id="ui-activity"', main)
        history = html[html.index('class="el-record-activity"'):]
        self.assertIn('id="ui-activity"', history)
        self.assertIn('id="ui-events"', history)

    def test_who_may_only_view_gets_no_pencil(self):
        from django.contrib.auth.models import Permission

        viewer = get_user_model().objects.create_user(email='viewer@example.com', password='x')
        get_user_model().objects.filter(pk=viewer.pk).update(is_staff=True, email_verified=timezone.now())
        viewer.user_permissions.set(Permission.objects.filter(content_type__app_label='radio_crestin',
                                                              codename='view_stations'))
        self.client.force_login(viewer)
        html = self.client.get(change(Stations, self.private.pk)).content.decode()
        self.assertNotIn('_fieldset=', html)
        self.assertNotIn('data-ui-dialog data-ui-size="md"', html)


class AutocompleteInContainerTests(StationsThemeTestCase):
    """The user: "all pages like …/stationsnowplaying/<id>/change/ should edit in modals". A form with Django's
    autocomplete opens in its container (it used to open as a page): the frame lists the scripts to load."""

    def test_a_now_playing_row_edits_in_its_container(self):
        url = change(StationsNowPlaying, self.zero.latest_station_now_playing_id, '?_edit=1')
        response = self.client.get(url, **DRAWER)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('HX-Redirect', response)
        self.assertContains(response, 'data-ui-frame')
        self.assertContains(response, 'admin-autocomplete')
        self.assertContains(response, 'autocomplete.js')


class StationFormTests(StationsThemeTestCase):
    def form_data(self, station, **extra):
        response = self.client.get(change(Stations, station.pk, '?_edit=1'))
        self.assertEqual(response.status_code, 200)
        data = {
            'title': station.title, 'slug': station.slug, 'station_type': station.station_type,
            'station_order': '0', 'website': station.website, 'stream_url': station.stream_url,
            'audio_gain_db': '0', 'metadata_timestamp_source': station.metadata_timestamp_source,
            'metadata_scrape_interval': '30', 'id3_metadata_delay_offset': '0',
            'allowed_platforms': ['web', 'ios'], 'transcode_enabled': 'on', 'is_public': 'on', 'check_uptime': 'on',
        }
        for formset in response.context['inline_admin_formsets']:
            prefix = formset.formset.prefix
            data.update({f'{prefix}-TOTAL_FORMS': '0', f'{prefix}-INITIAL_FORMS': '0',
                         f'{prefix}-MIN_NUM_FORMS': '0', f'{prefix}-MAX_NUM_FORMS': '1000'})
        data.update(extra)
        return data, [formset.formset.prefix for formset in response.context['inline_admin_formsets']]

    def test_the_edit_form_has_its_rows_and_platforms(self):
        response = self.client.get(change(Stations, 0, '?_edit=1'))
        self.assertContains(response, 'station_streams-TOTAL_FORMS')
        self.assertContains(response, 'name="allowed_platforms"')
        self.assertContains(response, 'Live transcoding')
        # A radio without items has no playlist items to edit; a playlist station has.
        self.assertNotContains(response, 'playlist_items-TOTAL_FORMS')
        self.assertContains(self.client.get(change(Stations, self.playlist.pk, '?_edit=1')),
                            'playlist_items-TOTAL_FORMS')

    def test_saving_keeps_platforms_and_adds_a_stream(self):
        station = make_station('fresh-radio')
        data, prefixes = self.form_data(station)
        self.assertIn('station_streams', prefixes)
        data.update({'station_streams-TOTAL_FORMS': '1', 'station_streams-0-stream_url': 'https://example.com/x.aac',
                     'station_streams-0-type': 'direct_stream', 'station_streams-0-station_stream_order': '0',
                     'station_streams-0-enabled': 'on'})
        response = self.client.post(change(Stations, station.pk, '?_edit=1'), data)
        self.assertIn(response.status_code, (302, 204), response.content[:2000])
        station.refresh_from_db()
        self.assertEqual(station.hidden_platforms, ['android', 'apple_tv', 'android_tv', 'desktop'])
        self.assertTrue(StationStreams.objects.filter(station=station, stream_url='https://example.com/x.aac').exists())

    def test_each_section_opens_its_own_form(self):
        from ..admin.stations import StationsAdmin

        for name, options in StationsAdmin.fieldsets:
            with self.subTest(section=str(name)):
                response = self.client.get(change(Stations, 0, f'?_fieldset={section_slug(name)}'))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, f'name="{options["fields"][0]}"')

    def test_a_section_with_the_slug_still_fills_it_from_the_name(self):
        response = self.client.get(change(StationGroups, self.group.pk, '?_fieldset=group'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(dict(response.context['adminform'].prepopulated_fields[0]['field'].form.fields).keys()
                         >= {'name', 'slug'}, True)

    def test_a_record_page_reads_its_record_once(self):
        with CaptureQueriesContext(connection) as queries:
            self.client.get(change(Stations, 0))
        reads = [q['sql'] for q in queries.captured_queries
                 if q['sql'].startswith('SELECT "stations"."id"') and '"stations"."id" = 0' in q['sql']]
        self.assertEqual(len(reads), 1, reads)

    def test_a_section_saves_only_its_fields(self):
        url = change(Stations, self.private.pk, f'?_fieldset={section_slug("Public details")}')
        response = self.client.post(url, {'website': 'https://example.com/nou', 'email': 'radio@example.com',
                                          'phone': '', 'whatsapp': '', 'feature_latest_post': 'on'})
        self.assertIn(response.status_code, (302, 204), response.content[:2000])
        self.private.refresh_from_db()
        self.assertEqual(self.private.website, 'https://example.com/nou')
        self.assertEqual(self.private.slug, 'private-radio')

    def test_the_edit_form_costs_the_same_however_many_rows(self):
        url = change(Stations, 0, '?_edit=1')
        category = StationMetadataFetchCategories.objects.create(slug='icecast')

        def add_rows(count, start):
            for index in range(start, start + count):
                StationsMetadataFetch.objects.create(station=self.zero, station_metadata_fetch_category=category,
                                                     url=f'https://example.com/{index}')
                group = StationGroups.objects.create(name=f'Grup {index}', slug=f'grup-{index}')
                StationToStationGroup.objects.create(station=self.zero, group=group)

        add_rows(1, 0)
        few = len(self.queries(url))
        add_rows(4, 1)
        self.assertEqual(len(self.queries(url)), few)

    def test_one_line_fields_are_one_line_inputs(self):
        html = self.client.get(change(Stations, 0, '?_edit=1')).content.decode()
        for name in ('title', 'email'):
            self.assertRegex(html, rf'<input[^>]*name="{name}"')
            self.assertNotRegex(html, rf'<textarea[^>]*name="{name}"')

    def test_the_add_page_fills_the_slug_from_the_title(self):
        response = self.client.get(reverse('admin:radio_crestin_stations_add'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'django-admin-prepopulated-fields-constants')


class LiveInTheStationsListTests(StationsThemeTestCase):
    """The user, on the Live list: "everything like this should have been moved in stations". The Stations list has
    its tabs (Down, Not reporting, Not checked; Live for Up), its badge says for how long, and the check's latency,
    time and problem are columns to choose; a station's page has its uptime (Listening) and its history (Metadata).
    Their lists redirect there."""

    def test_now_playing(self):
        """On each station's page (the user: "can be removed as it can be integrated directly in stations page"): the
        list leads to the stations."""
        url = reverse('admin:radio_crestin_stationsnowplaying_changelist')
        self.assertRedirects(self.client.get(url), LIST, fetch_redirect_response=False)
        self.assertContains(self.client.get(change(Stations, 0)), 'src="https://example.com/cover.jpg"')

    def test_now_playing_page(self):
        now_playing = self.zero.latest_station_now_playing
        response = self.client.get(change(StationsNowPlaying, now_playing.pk))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Cântec nou — Artist')
        self.assertContains(response, change(Stations, 0))

    def test_the_stations_list_has_the_uptime_tabs(self):
        def shown(view):
            return self.pks(self.client.get(f'{LIST}?view={view}'))

        self.assertEqual(shown('down'), {self.down.pk})
        self.assertEqual(shown('not_reporting'), {self.quiet.pk})
        self.assertEqual(shown('not_checked'), {self.unchecked.pk})
        self.assertNotIn(self.quiet.pk, shown('live'))

    def test_the_uptime_list_leads_to_them(self):
        url = reverse('admin:radio_crestin_stationsuptime_changelist')
        for view, tab in (('down', 'down'), ('up', 'live'), ('not_reporting', 'not_reporting'),
                          ('not_checked', 'not_checked')):
            with self.subTest(view):
                self.assertRedirects(self.client.get(url, {'view': view}), f'{LIST}?view={tab}',
                                     fetch_redirect_response=False)
        self.assertRedirects(self.client.get(url), LIST, fetch_redirect_response=False)
        self.assertRedirects(self.client.get(url, {'station__id__exact': 0}), change(Stations, 0),
                             fetch_redirect_response=False)
        self.assertEqual(self.client.get(change(StationsUptime, self.zero.latest_station_uptime_id)).status_code, 200)

    def test_the_badge_says_for_how_long_and_the_check_is_there_to_choose(self):
        StationsUptime.objects.filter(pk=self.zero.latest_station_uptime_id).update(
            status_since=timezone.now() - timedelta(hours=3))
        html = self.client.get(LIST).content.decode()
        self.assertIn('Live for 3 h', html)
        self.assertNotIn('column-latency_cell', html)  # hidden until chosen (Table settings)
        with patch.object(StationsAdmin, 'default_hidden_columns', ()):
            html = self.client.get(LIST).content.decode()
        for words in ('Latency', 'Checked', 'Problem', '120 ms', 'Connection refused'):
            self.assertIn(words, html)

    def test_a_station_page_has_its_check_whole(self):
        listening = self.client.get(change(Stations, self.down.pk)).content.decode()
        listening = listening[listening.index('id="ui-listening"'):listening.index('id="ui-public"')]
        self.assertIn('Connection refused', listening)
        self.assertIn('What the check found', listening)  # its report, folded
        self.assertNotIn('View the uptime check', listening)

    def test_the_history_list_leads_to_the_station_or_the_song(self):
        url = reverse('admin:radio_crestin_stationsnowplayinghistory_changelist')
        song = self.zero.latest_station_now_playing.song
        self.assertRedirects(self.client.get(url), LIST, fetch_redirect_response=False)
        self.assertRedirects(self.client.get(url, {'station__id__exact': 0}), change(Stations, 0),
                             fetch_redirect_response=False)
        self.assertRedirects(self.client.get(url, {'song__id__exact': song.pk}), change(Songs, song.pk),
                             fetch_redirect_response=False)
        played = StationsNowPlayingHistory.objects.create(station=self.zero, timestamp=timezone.now(), song=song)
        self.assertEqual(self.client.get(change(StationsNowPlayingHistory, played.pk)).status_code, 200)
        self.assertNotIn(f'{url}?', self.client.get(change(Songs, song.pk)).content.decode())  # no "N results" to it

    def test_filters_are_named_as_the_columns(self):
        response = self.client.get(LIST)
        self.assertEqual([str(spec.title) for spec in response.context['cl'].filter_specs],
                         ['Update email', 'Disabled', 'Public', 'Type', 'Live transcoding', 'Check uptime',
                          'Song changes come from', 'Feature the latest post', 'Groups', 'Created at'])


class SetupListsTests(StationsThemeTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.stream = StationStreams.objects.create(station=cls.zero, stream_url='https://example.com/s.mp3',
                                                   type='direct_stream')
        category = StationMetadataFetchCategories.objects.create(slug='shoutcast')
        cls.scraper = StationsMetadataFetch.objects.create(station=cls.zero, station_metadata_fetch_category=category,
                                                           url='https://example.com/stats')
        cls.item = StationPlaylistItems.objects.create(station=cls.playlist, url='https://example.com/a.mp3')
        cls.category = category

    def test_lists_and_pages(self):
        """A station's own records are on its page, their lists leading there (the user: "everything like this should
        have been moved in stations"); a group has its list."""
        membership = StationToStationGroup.objects.get(station=self.zero)
        records = [
            (StationStreams, self.stream, 'https://example.com/s.mp3'),
            (StationsMetadataFetch, self.scraper, 'shoutcast'),
            (StationPlaylistItems, self.item, 'https://example.com/a.mp3'),
            (StationToStationGroup, membership, 'Muzică'),
        ]
        for model, record, words in records:
            with self.subTest(model=model.__name__):
                listed = reverse(f'admin:radio_crestin_{model._meta.model_name}_changelist')
                self.assertRedirects(self.client.get(listed), LIST, fetch_redirect_response=False)
                self.assertRedirects(self.client.get(listed, {'station__id__exact': record.station_id}),
                                     change(Stations, record.station_id), fetch_redirect_response=False)
                self.assertContains(self.client.get(change(Stations, record.station_id)), words)
                self.assertEqual(self.client.get(change(model, record.pk)).status_code, 200)
        groups = self.client.get(reverse('admin:radio_crestin_stationgroups_changelist'))
        self.assertContains(groups, 'Muzică')
        self.assertEqual(self.client.get(change(StationGroups, self.group.pk)).status_code, 200)

    def test_a_groups_memberships_lead_to_its_stations(self):
        url = reverse('admin:radio_crestin_stationtostationgroup_changelist')
        self.assertRedirects(self.client.get(url, {'group__id__exact': self.group.pk}),
                             f'{LIST}?groups__id__exact={self.group.pk}', fetch_redirect_response=False)

    def test_the_create_menu_says_what_each_is(self):
        html = self.client.get(LIST).content.decode()
        self.assertIn('A radio, TV or playlist station the apps play', html)

    def test_groups_are_the_stations_second_tab(self):
        # As Announcements' categories: one sidebar entry, a tab each; a group is added from its tab.
        groups_list = reverse('admin:radio_crestin_stationgroups_changelist')
        for url in (LIST, groups_list):
            with self.subTest(url):
                html = self.client.get(url).content.decode()
                self.assertIn(f'href="{LIST}"', html)
                self.assertIn(f'href="{groups_list}"', html)
        self.assertContains(self.client.get(groups_list), 'Add group')

    def test_groups_say_how_many_stations(self):
        response = self.client.get(reverse('admin:radio_crestin_stationgroups_changelist'))
        self.assertContains(response, '1 station<')  # a phone's card has no column titles

    def test_addresses_and_names_are_one_line_inputs(self):
        forms = [
            (reverse('admin:radio_crestin_stationstreams_add') + '?station=0', 'stream_url'),
            (change(StationsMetadataFetch, self.scraper.pk, '?_edit=1'), 'url'),
            (change(StationPlaylistItems, self.item.pk, '?_edit=1'), 'url'),
            (change(StationGroups, self.group.pk, '?_edit=1'), 'name'),
            (change(Stations, 0, '?_edit=1'), 'station_streams-0-stream_url'),
        ]
        for url, name in forms:
            with self.subTest(field=name):
                html = self.client.get(url).content.decode()
                self.assertRegex(html, rf'<input[^>]*name="{name}"')

    def test_no_results_says_what_the_search_looks_in(self):
        response = self.client.get(LIST + '?q=zzzz')
        self.assertContains(response, 'Search by name, slug, website or email')
        self.assertContains(response, 'Try searching by name, slug, website or email.')

    def test_labels_are_sentence_case(self):
        pages = {
            change(StationsMetadataFetch, self.scraper.pk, '?_edit=1'): ['Split character', 'Station name regex',
                                                                         'Dirty metadata'],
            change(Stations, 0, '?_edit=1'): ['Split character', 'Order'],
        }
        for url, labels in pages.items():
            html = self.client.get(url).content.decode()
            for label in labels:
                self.assertIn(f'>{label}', html)
            for old in ('Split Character', 'Station Stream Order', 'Station to Station Group Order'):
                self.assertNotIn(old, html)

    def test_station_page_leaves_the_latest_pointers_to_their_modules(self):
        html = self.client.get(change(Stations, 0)).content.decode()
        self.assertNotIn('Latest Station Uptime', html)
        self.assertNotIn('Latest Now Playing', html)
        self.assertIn('name="latest_station_uptime"', self.client.get(change(Stations, 0, '?_edit=1')).content.decode())

    def test_each_table_is_under_its_section_with_its_actions(self):
        """Scrapers under Metadata, playlist items under Listening (a playlist station's), groups under Platforms: a
        row opens its form in the drawer, "+" adds one with the station filled in, the "…" deletes it; playlist items
        move up and down too."""
        second = StationPlaylistItems.objects.create(station=self.playlist, url='https://example.com/b.mp3',
                                                     playlist_item_order=5)
        membership = StationToStationGroup.objects.get(station=self.zero)
        pages = [
            (self.zero, 'ui-metadata', StationsMetadataFetch, self.scraper),
            (self.zero, 'ui-platforms', StationToStationGroup, membership),
            (self.playlist, 'ui-listening', StationPlaylistItems, self.item),
        ]
        for station, section, model, record in pages:
            with self.subTest(model=model.__name__):
                html = self.client.get(change(Stations, station.pk)).content.decode()
                start = html.index(f'id="{section}"')
                part = html[start:html.index('</section>', start)]
                self.assertIn(f'href="{change(model, record.pk, "?_edit=1")}" data-ui-drawer', part)
                add = reverse(f'admin:radio_crestin_{model._meta.model_name}_add')
                self.assertIn(f'{add}?station={station.pk}', part)
                delete = reverse(f'admin:radio_crestin_{model._meta.model_name}_delete', args=(record.pk,))
                self.assertIn(delete, part)
        html = self.client.get(change(Stations, self.playlist.pk)).content.decode()
        # The apps' order, newest first: the higher order on top, moving only down; the other only up.
        self.assertLess(html.index('https://example.com/b.mp3'), html.index('https://example.com/a.mp3'))
        move = 'admin:radio_crestin_stationplaylistitems_move_{}'
        self.assertIn(reverse(move.format('down'), args=(second.pk,)), html)
        self.assertNotIn(reverse(move.format('up'), args=(second.pk,)), html)
        self.assertIn(reverse(move.format('up'), args=(self.item.pk,)), html)

    def test_deleting_one_goes_back_to_its_station(self):
        membership = StationToStationGroup.objects.get(station=self.zero)
        for model, record in ((StationToStationGroup, membership), (StationStreams, self.stream)):
            with self.subTest(model=model.__name__):
                delete = reverse(f'admin:radio_crestin_{model._meta.model_name}_delete', args=(record.pk,))
                response = self.client.post(delete, {'post': 'yes'})
                listed = reverse(f'admin:radio_crestin_{model._meta.model_name}_changelist')
                self.assertRedirects(response, f'{listed}?station__id__exact=0', fetch_redirect_response=False)
                self.assertRedirects(self.client.get(response['Location']), change(Stations, 0),
                                     fetch_redirect_response=False)
                self.assertFalse(model.objects.filter(pk=record.pk).exists())

    def test_moving_a_playlist_item_keeps_the_apps_newest_first(self):
        second = StationPlaylistItems.objects.create(station=self.playlist, url='https://example.com/b.mp3',
                                                     playlist_item_order=5)
        response = self.client.post(reverse('admin:radio_crestin_stationplaylistitems_move_up', args=(self.item.pk,)))
        self.assertRedirects(response, change(Stations, self.playlist.pk, '#ui-listening'),
                             fetch_redirect_response=False)
        from ..services import station_order

        self.assertEqual(station_order.PLAYLIST_ITEMS.ordered_ids(self.playlist.pk), [self.item.pk, second.pk])
        self.item.refresh_from_db()
        self.assertEqual((self.item.playlist_item_order, self.item.order), (2, 2))  # the first the highest

    def test_a_stream_is_added_from_the_station_in_the_drawer(self):
        url = reverse('admin:radio_crestin_stationstreams_add') + '?station=0'
        response = self.client.get(url, HTTP_X_UI_CONTAINER='drawer', HTTP_HX_REQUEST='true')
        self.assertEqual(response.status_code, 200)  # the drawer itself, not a page to go to
        self.assertContains(response, 'Aripi Spre Cer')  # locked to station 0

    def test_the_station_page_links_its_rows_and_lists(self):
        response = self.client.get(change(Stations, 0))
        # A stream is edited only here: its row opens its form in the drawer, and no "N results" leads to its list.
        self.assertContains(response, f'href="{change(StationStreams, self.stream.pk, "?_edit=1")}" data-ui-drawer')
        self.assertContains(response, change(StationsMetadataFetch, self.scraper.pk))
        streams = reverse('admin:radio_crestin_stationstreams_changelist')
        self.assertNotContains(response, f'{streams}?station__id__exact=0')
        self.assertContains(response, reverse('admin:radio_crestin_stationstreams_add') + '?station=0')


class StreamsOnTheStationPageTests(StationsThemeTestCase):
    """The user: "/portal/radio_crestin/stationstreams/ should be integrated in each station directly, no need for this
    admin page". Listening lists every stream: its type, its URL to copy, the order the apps try them in and whether
    it works; a row opens its form in the drawer, its "…" moves it up or down; "+" adds one."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from ..management.commands.check_hls_streams import TRANSCODED_HLS_PREFIX

        def stream(station, url, kind='direct_stream', order=0, **extra):
            return StationStreams.objects.create(station=station, stream_url=url, type=kind,
                                                 station_stream_order=order, **extra)

        cls.main = stream(cls.zero, cls.zero.stream_url, order=1)  # what the uptime check checks
        cls.hls = stream(cls.zero, f'{TRANSCODED_HLS_PREFIX}aripi-spre-cer/index.m3u8', 'HLS', order=2)
        cls.other = stream(cls.zero, 'https://example.com/other.mp3', 'proxied_stream', order=3)
        cls.disabled = stream(cls.zero, 'https://example.com/old.mp3', order=4, enabled=False)
        cls.orphan_hls = stream(cls.playlist, f'{TRANSCODED_HLS_PREFIX}playlist-station/index.m3u8', 'HLS')

    def streams(self, station):
        html = self.client.get(change(Stations, station.pk)).content.decode()
        start = html.index('>Streams</h3>')
        return html[start:html.index('</table>', start)]

    def move(self, stream, direction):
        return reverse(f'admin:radio_crestin_stationstreams_move_{direction}', args=(stream.pk,))

    def test_each_stream_shows_its_type_url_order_and_health(self):
        streams = self.streams(self.zero)
        for words in ('Direct stream', 'HLS', 'Proxied stream', 'Type', 'Stream URL', 'Order', 'Health'):
            self.assertIn(words, streams)
        self.assertIn(f'data-copy="{self.other.stream_url}"', streams)
        self.assertIn(f'title="{self.other.stream_url}"', streams)  # one line, whole on hover
        self.assertEqual(streams.count('>Up<'), 1)  # our HLS: the pod's report
        self.assertEqual(streams.count('>Not checked<'), 1)  # the station's own stream: no check of it yet
        self.assertEqual(streams.count('<td>—</td>'), 1)  # another host's: nothing checks it
        self.assertIn('>Disabled<', streams)
        self.assertIn('>No transcoding<', self.streams(self.playlist))  # a playlist nobody makes

    def test_our_hls_without_a_pod_says_so_on_either_host(self):
        legacy = StationStreams.objects.create(station=self.private, type='HLS',
                                               stream_url='https://hls.radiocrestin.ro/hls/private-radio/index.m3u8')
        self.assertIn('>No pod<', self.streams(self.private))  # private: the pods run for public stations only
        StationStreams.objects.filter(pk=legacy.pk).update(station=self.playlist)
        self.assertEqual(self.streams(self.playlist).count('>No transcoding<'), 2)

    def test_a_row_opens_its_form_in_the_drawer_and_there_is_no_list_to_go_to(self):
        streams = self.streams(self.zero)
        self.assertIn(f'href="{change(StationStreams, self.other.pk, "?_edit=1")}" data-ui-drawer', streams)
        html = self.client.get(change(Stations, 0)).content.decode()
        streams_list = reverse('admin:radio_crestin_stationstreams_changelist')
        self.assertNotIn(f'href="{streams_list}"', html)
        self.assertNotIn(f'href="{streams_list}?', html)
        self.assertEqual(self.client.get(change(StationStreams, self.other.pk, '?_edit=1'), **DRAWER).status_code,
                         200)

    def test_the_first_moves_only_down_and_the_last_only_up(self):
        html = self.client.get(change(Stations, 0)).content.decode()
        self.assertNotIn(self.move(self.main, 'up'), html)
        self.assertIn(self.move(self.main, 'down'), html)
        self.assertIn(self.move(self.disabled, 'up'), html)
        self.assertNotIn(self.move(self.disabled, 'down'), html)
        self.assertEqual(self.client.post(self.move(self.disabled, 'down')).status_code, 403)

    def test_moving_one_swaps_it_with_its_neighbour_in_the_apps_order(self):
        response = self.client.post(self.move(self.other, 'up'))
        self.assertRedirects(response, change(Stations, 0, '#ui-listening'), fetch_redirect_response=False)
        from ..services import station_order

        self.assertEqual(station_order.STREAMS.ordered_ids(0),
                         [self.main.pk, self.other.pk, self.hls.pk, self.disabled.pk])
        self.assertEqual(list(StationStreams.objects.filter(station=self.zero).order_by('order', 'id')
                              .values_list('order', flat=True)), [1, 2, 3, 4])

    def test_a_link_to_a_move_asks_first(self):
        response = self.client.get(self.move(self.other, 'up'))
        self.assertEqual(response.status_code, 200)  # the confirmation, whose button POSTs it
        from ..services import station_order

        self.assertEqual(station_order.STREAMS.ordered_ids(0),
                         [self.main.pk, self.hls.pk, self.other.pk, self.disabled.pk])

    def test_streams_with_the_same_order_get_their_own_places(self):
        StationStreams.objects.filter(station=self.zero).update(station_stream_order=0, order=0)
        self.client.post(self.move(self.disabled, 'up'))
        from ..services import station_order

        self.assertEqual(station_order.STREAMS.ordered_ids(0),
                         [self.main.pk, self.hls.pk, self.disabled.pk, self.other.pk])

    def test_who_may_only_view_opens_its_page_and_moves_nothing(self):
        from django.contrib.auth.models import Permission

        viewer = get_user_model().objects.create_user(email='viewer@example.com', password='x')
        get_user_model().objects.filter(pk=viewer.pk).update(is_staff=True, email_verified=timezone.now())
        viewer.user_permissions.set(Permission.objects.filter(
            content_type__app_label='radio_crestin', codename__in=('view_stations', 'view_stationstreams')))
        self.client.force_login(viewer)
        streams = self.streams(self.zero)
        self.assertIn(f'href="{change(StationStreams, self.other.pk)}"', streams)
        self.assertNotIn('_edit=1', streams)
        self.assertNotIn('move-up', streams)
        self.assertEqual(self.client.post(self.move(self.other, 'up')).status_code, 403)


class NowPlayingOnTheStationPageTests(StationsThemeTestCase):
    """The user: "/portal/radio_crestin/stationsnowplaying/ can be removed as it can be integrated directly in stations
    page, nicely integrated in the right sections". The header says what plays (cover, song, since, listeners; the
    song links to its page); Metadata says what reported it, the title as received and everything it sent (folded),
    and lists the last 20 songs with their times."""

    def metadata(self, station):
        html = self.client.get(change(Stations, station.pk)).content.decode()
        return html[html.index('id="ui-metadata"'):html.index('id="ui-platforms"')]

    def test_the_header_links_the_song_to_its_page(self):
        html = self.client.get(change(Stations, 0)).content.decode()
        head = html[html.index('id="ui-detail-head"'):html.index('id="ui-station"')]
        self.assertIn(change(Songs, self.zero.latest_station_now_playing.song_id), head)
        self.assertNotIn(change(StationsNowPlaying, self.zero.latest_station_now_playing_id), html)

    def test_metadata_says_what_reported_it_and_what_it_sent(self):
        metadata = self.metadata(self.zero)
        self.assertIn('Stream title', metadata)
        self.assertIn('Its streaming pod reads the titles in the stream.', metadata)
        self.assertIn('Artist - Cântec nou', metadata)  # the title received
        self.assertIn('What the station sent', metadata)
        self.assertIn('<pre class="el-log-pre', metadata)
        self.assertIn('&quot;raw_title&quot;: &quot;Artist - Cântec nou&quot;', metadata)
        self.assertNotIn('View details', metadata)

    def test_a_scrapers_report_says_how_many_answered(self):
        StationsNowPlaying.objects.filter(pk=self.zero.latest_station_now_playing_id).update(
            raw_data={'results': [{'priority': 1}, {'priority': 2}], 'merged_data': {}})
        metadata = self.metadata(self.zero)
        self.assertIn('>Scrapers', metadata)
        self.assertIn('2 scrapers answered', metadata)

    def test_the_last_10_songs_with_their_times(self):
        now = timezone.now()
        StationsNowPlayingHistory.objects.bulk_create([
            StationsNowPlayingHistory(station=self.zero, timestamp=now - timedelta(minutes=4 * index),
                                      timestamp_source='id3_metadata')
            for index in range(25)
        ])
        metadata = self.metadata(self.zero)
        history = metadata[metadata.index('>History</h3>'):]
        self.assertEqual(history.split('</table>')[0].count('<tr'), 11)  # its head and the latest 10 (of thousands)
        self.assertIn('Played at', history)
        self.assertIn('<time class="tabular-nums"', history)
        self.assertNotIn('25 results', history)  # its list leads back here: no "N results"


class StationNoteTests(StationsThemeTestCase):
    """A station's note for staff (admin/station_notes.py): the newest pinned record note, in the header, the
    dialog that adds one, Recent activity's composer redrawing the header, and the list's mark and column."""
    NOTE = 'Oprită: difuzează muzică generată de AI.'
    DIALOG = {'HTTP_X_UI_CONTAINER': 'dialog', 'HTTP_HX_REQUEST': 'true'}

    def note_url(self, station):
        return reverse('admin:radio_crestin_stations_note', args=(station.pk,))

    def head(self, station):
        html = self.client.get(change(Stations, station.pk)).content.decode()
        return html, html[html.index('id="ui-detail-head"'):html.index('id="ui-station"')]

    def test_a_station_without_a_note_offers_add_note_in_its_header(self):
        html, head = self.head(self.off)
        self.assertIn(f'href="{self.note_url(self.off)}" data-ui-dialog', head)
        self.assertIn('Add note', head)

    def test_the_dialog_adds_a_pinned_note_that_the_header_shows_with_who_and_when(self):
        dialog = self.client.get(self.note_url(self.off), **self.DIALOG)
        self.assertEqual(dialog.status_code, 200)
        self.assertContains(dialog, 'name="body"')
        self.assertContains(dialog, 'partners never see it')
        saved = self.client.post(self.note_url(self.off), {'body': self.NOTE}, **self.DIALOG)
        self.assertEqual(saved.status_code, 204)
        self.assertIn('ui:saved', saved['HX-Trigger'])
        note = Note.objects.on(self.off).get()
        self.assertTrue(note.pinned)
        self.assertEqual(note.author, self.admin)
        html, head = self.head(self.off)
        self.assertIn(self.NOTE, head)
        self.assertIn(note.author_name, head)
        self.assertIn('Change note', head)
        self.assertNotIn('el-note-card', html)  # the header says it: no yellow card in the rail

    def test_the_pencil_starts_from_the_note_and_unchanged_text_adds_nothing(self):
        Note.objects.create(record=self.off, author=self.admin, body=self.NOTE)
        self.assertContains(self.client.get(self.note_url(self.off), **self.DIALOG), self.NOTE)
        self.client.post(self.note_url(self.off), {'body': self.NOTE}, **self.DIALOG)
        self.assertEqual(Note.objects.on(self.off).count(), 1)
        self.client.post(self.note_url(self.off), {'body': 'Repornită după verificare.'}, **self.DIALOG)
        self.assertEqual(Note.objects.on(self.off).count(), 2)  # the earlier one stays in Recent activity
        _html, head = self.head(self.off)
        self.assertIn('Repornită după verificare.', head)
        self.assertNotIn(self.NOTE, head)

    def test_an_empty_note_comes_back_with_its_error(self):
        response = self.client.post(self.note_url(self.off), {'body': '  '}, **self.DIALOG)
        self.assertEqual(response.status_code, 422)
        self.assertFalse(Note.objects.on(self.off).exists())

    def test_recent_activity_redraws_the_header_line(self):
        url = reverse('admin:radio_crestin_stations_note_add', args=(self.off.pk,))
        response = self.client.post(url, {'body': self.NOTE}, HTTP_HX_REQUEST='true')
        html = response.content.decode()
        self.assertIn('id="station-note" class="inline-flex flex-wrap items-center gap-x-2 gap-y-1" hx-swap-oob="true"',
                      html)
        self.assertIn(self.NOTE, html[html.index('id="station-note"'):])
        self.assertTrue(html.rstrip().endswith('<div id="ui-rail-note" hx-swap-oob="true"></div>'))
        note = Note.objects.on(self.off).get()
        unpin = reverse('admin:radio_crestin_stations_note_pin', args=(self.off.pk, note.pk))
        html = self.client.post(unpin, HTTP_HX_REQUEST='true').content.decode()
        self.assertNotIn(self.NOTE, html[html.index('id="station-note"'):])  # unpinned: "Add note" again
        self.assertIn('Add note', html[html.index('id="station-note"'):])

    def test_the_list_marks_a_station_with_a_note_and_has_its_column_to_choose(self):
        Note.objects.create(record=self.off, author=self.admin, body=self.NOTE)
        Note.objects.create(record=self.down, author=self.admin, body='Doar în istoric.', pinned=False)
        html = self.client.get(LIST).content.decode()
        self.assertIn(f'data-tip="{self.NOTE}"', html)
        self.assertNotIn('Doar în istoric.', html)  # an unpinned note isn't the station's note
        self.assertIn('note_cell', StationsAdmin.default_hidden_columns)
        cells = {row.pk: StationsAdmin.note_cell(None, row)
                 for row in self.client.get(LIST).context['cl'].result_list}
        self.assertEqual(cells[self.off.pk], self.NOTE)
        self.assertIsNone(cells[self.down.pk])
