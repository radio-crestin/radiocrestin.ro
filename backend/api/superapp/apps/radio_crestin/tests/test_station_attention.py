"""Why a station needs attention, said in the stations list (its Reason column, each tab's count) and counted in the
sidebar's badge only while it is a problem of lately (services/station_health.py); and the Email badge, which follows
the inbox at once (signals/unread_emails.py)."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ..models import StationKind, Stations, StationsUptime
from ..services import station_health
from .helpers import make_station
from .test_overview import NOW, with_now_playing, with_uptime
from .test_sidebar import badges, sidebar

LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}


def fleet(now):
    """A station of each kind, at `now`."""
    live = make_station('live')
    with_uptime(live, at=now)
    with_now_playing(live, song_started=now)
    down = make_station('down')
    with_uptime(down, is_up=False, at=now)
    StationsUptime.objects.filter(station=down).update(status_since=now - timedelta(hours=2))
    silent = make_station('silent')
    with_uptime(silent, at=now - timedelta(minutes=30))
    with_now_playing(silent, song_started=now)
    stuck = make_station('stuck')  # titles stopped today
    with_uptime(stuck, at=now)
    with_now_playing(stuck, song_started=now - timedelta(hours=5))
    titleless = make_station('titleless')  # sends no titles: its last song is weeks old
    with_uptime(titleless, at=now)
    with_now_playing(titleless, song_started=now - timedelta(days=21))
    never = make_station('never-a-song')  # never had a song
    with_uptime(never, at=now)
    playlist = make_station('playlist', station_type=StationKind.PLAYLIST)
    with_uptime(playlist, at=now)


def loaded(slug):
    return Stations.objects.select_related('latest_station_uptime', 'latest_station_now_playing').get(slug=slug)


@override_settings(CACHES=LOCMEM)
class ReasonTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        fleet(NOW)

    def test_each_station_says_why_and_for_how_long(self):
        reasons = {slug: station_health.reason(loaded(slug), NOW) for slug in
                   ('live', 'down', 'silent', 'stuck', 'titleless', 'never-a-song', 'playlist')}
        self.assertEqual(reasons, {
            'live': '', 'playlist': '',
            'down': 'Down for 2 h',
            'silent': 'Not reporting for 30 min',
            'stuck': 'No new song for 5 h',
            'titleless': 'No new song for 21 days',
            'never-a-song': 'No new song',
        })

    def test_the_reason_agrees_with_the_tab(self):
        listed = Stations.objects.filter(station_health.needs_attention_q(NOW)).values_list('slug', flat=True)
        with_reason = {slug for slug in Stations.objects.values_list('slug', flat=True)
                       if station_health.reason(loaded(slug), NOW)}
        self.assertEqual(set(listed), with_reason)

    def test_the_badge_counts_problems_of_lately_not_stations_without_titles(self):
        counted = Stations.objects.filter(station_health.badge_q(NOW)).values_list('slug', flat=True)
        self.assertEqual(set(counted), {'down', 'silent', 'stuck'})


@override_settings(CACHES=LOCMEM)
class StationsListTests(TestCase):
    def setUp(self):
        cache.clear()
        fleet(timezone.now())
        self.admin = get_user_model().objects.create_superuser(email='admin@example.com', password='x')
        self.client.force_login(self.admin)

    def test_the_attention_tab_shows_each_reason(self):
        response = self.client.get(reverse('admin:radio_crestin_stations_changelist') + '?view=attention')
        self.assertEqual(response.status_code, 200)
        columns = response.context['cl'].list_display
        self.assertEqual([c for c in columns if c != 'action_checkbox'][:2], ['station_cell', 'reason_cell'])
        for reason in ('Down for 2 h', 'Not reporting for 30 min', 'No new song for 21 days'):
            self.assertContains(response, reason)

    def test_other_tabs_keep_the_reason_among_the_columns_to_choose(self):
        response = self.client.get(reverse('admin:radio_crestin_stations_changelist'))
        self.assertNotIn('reason_cell', response.context['cl'].list_display)

    def test_every_tab_says_how_many_stations_it_holds(self):
        response = self.client.get(reverse('admin:radio_crestin_stations_changelist'))
        counts = {tab.key: tab.count for tab in response.context['cl'].ui_tabs()}
        self.assertEqual((counts[''], counts['attention'], counts['down'], counts['playlists']), (7, 5, 1, 1))

    def test_the_sidebar_badge_leaves_out_stations_without_titles(self):
        self.assertEqual(badges(self.admin)['Stations'], '3')


@override_settings(CACHES=LOCMEM)
class EmailBadgeTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = get_user_model().objects.create_superuser(email='admin@example.com', password='x')

    def email_badge(self):
        messages = next(item for group in sidebar(self.admin) for item in group['items']
                        if str(item['title']) == 'Messages')
        return next(sub for sub in messages['ui_children'] if str(sub['title']) == 'Email').get('badge')

    def test_archiving_a_conversation_takes_it_off_the_badge_at_once(self):
        from superapp.apps.email.services import inbound
        from superapp.apps.email.tests.helpers import mailbox

        email = inbound.record(mailbox(), from_email='ion@exemplu.test', from_name='Ion', subject='Program',
                               text='Bună ziua')
        self.assertEqual(self.email_badge(), '1')  # now kept for 30 s
        thread = email.thread
        thread.is_archived = True
        thread.save(update_fields=['is_archived', 'updated_at'])
        self.assertFalse(self.email_badge())
