"""The admin's Overview (/portal/): each widget's numbers on a small fixture (services/overview.py), the page and its
widgets for staff, a widget hidden without its permission, and one query per widget (overview_widgets.py)."""

from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from superapp.apps.admin_portal.components.charts import ChartPlaceholder
from superapp.apps.admin_portal.components.charts.placeholder import KINDS as PLACEHOLDER_KINDS
from superapp.apps.admin_portal.ui.dashboard.periods import window_between
from superapp.apps.admin_portal.ui.dashboard.registry import registered

from ..models import (
    Agreement, Announcement, AnnouncementStatus, AppUsers, Artists, ContactMessage, HlsListenerMinute,
    ListeningSessions, PushSchedule,
    Reviews, Songs, StationKind, Stations, StationsNowPlaying, StationsNowPlayingHistory, StationsUptime,
)
from ..models.agreements import AgreementStatus
from ..models.contact_messages import ContactStatus
from ..services import overview, station_health
from ..overview_widgets import DEFAULTS, EMPTY_TEXTS, PAGE
from .helpers import make_station

LOCMEM_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
BERLIN = ZoneInfo('Europe/Berlin')
NOW = datetime(2026, 12, 10, 15, 0, tzinfo=BERLIN)
TODAY = NOW.date()
ZEROS = ('listening_now', 'reported_listeners')  # listener cards: a quiet station's are zeros, never words
ALL_CLEAR = {'stations_attention': 'No station needs attention', 'new_messages': 'No messages waiting'}


def window(first=TODAY, last=TODAY, interval='hour', compare='none'):
    return window_between(first, last, interval, compare, now=NOW)


def staff(email='staff@example.com', *codenames):
    user = get_user_model().objects.create_user(email=email, password='x')
    user.is_staff = True
    user.email_verified = timezone.now()
    user.save()
    user.user_permissions.set(Permission.objects.filter(content_type__app_label='radio_crestin', codename__in=codenames))
    return user


def with_uptime(station, *, is_up=True, at=NOW, reason=''):
    uptime = StationsUptime.objects.create(station=station, timestamp=at, is_up=is_up, raw_data={'reason': reason})
    Stations.objects.filter(pk=station.pk).update(latest_station_uptime=uptime)
    return uptime


def with_now_playing(station, *, song_started=NOW, listeners=None, updated=NOW):
    now_playing = StationsNowPlaying.objects.create(station=station, timestamp=song_started, listeners=listeners,
                                                    raw_data={})
    StationsNowPlaying.objects.filter(pk=now_playing.pk).update(updated_at=updated)
    Stations.objects.filter(pk=station.pk).update(latest_station_now_playing=now_playing)
    return now_playing


def streamed(minute, **by_slug):
    """A recorded minute of our HLS listeners (services/hls_listeners.py), by station slug; none: nobody."""
    stations = {station.slug: station for station in Stations.objects.filter(slug__in=by_slug)}
    rows = [HlsListenerMinute(minute=minute, station=stations[slug], listeners=n) for slug, n in by_slug.items() if n]
    rows.append(HlsListenerMinute(minute=minute, listeners=sum(by_slug.values())))
    HlsListenerMinute.objects.bulk_create(rows)


def played(station, song, at, *, listeners=None, started=None):
    return StationsNowPlayingHistory.objects.create(station=station, song=song, timestamp=at, listeners=listeners,
                                                    song_started_at=started or at)


@override_settings(CACHES=LOCMEM_CACHE)
class StationHealthTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.live = make_station('live')
        with_uptime(cls.live)
        with_now_playing(cls.live)
        cls.down = make_station('down')
        with_uptime(cls.down, is_up=False, at=NOW - timedelta(seconds=20), reason='ffmpeg exited')
        StationsUptime.objects.filter(station=cls.down).update(status_since=NOW - timedelta(hours=2))
        cls.silent = make_station('silent')
        with_uptime(cls.silent, at=NOW - timedelta(minutes=30))
        with_now_playing(cls.silent)
        cls.never = make_station('never')  # no uptime report at all
        cls.stuck = make_station('stuck')
        with_uptime(cls.stuck)
        with_now_playing(cls.stuck, song_started=NOW - timedelta(hours=5))
        cls.playlist = make_station('playlist', station_type=StationKind.PLAYLIST)
        with_uptime(cls.playlist)  # no song info, and needs none
        cls.disabled = make_station('disabled', disabled=True)
        with_uptime(cls.disabled, is_up=False)

    def test_counts_enabled_stations_by_state(self):
        counts = overview.station_counts(NOW)
        self.assertEqual((counts.enabled, counts.live, counts.down, counts.not_reporting), (6, 3, 1, 2))

    def test_lists_the_most_serious_issue_first_and_counts_them_all(self):
        rows = overview.stations_needing_attention(NOW)
        self.assertEqual(rows.total, 4)
        self.assertEqual(
            [(row.title, row.issue) for row in rows],
            [('down', station_health.DOWN), ('silent', station_health.NOT_REPORTING),
             ('never', station_health.NOT_REPORTING), ('stuck', station_health.NO_NEW_SONG)],
        )
        down, silent, never, stuck = rows
        self.assertEqual((down.reason, down.label, down.tone), ('ffmpeg exited', 'Down', 'bad'))
        self.assertEqual(down.since, NOW - timedelta(hours=2))  # when it went down, not its last report
        self.assertEqual(silent.since, NOW - timedelta(minutes=30))
        self.assertIsNone(never.since)
        self.assertEqual(stuck.since, NOW - timedelta(hours=5))

    def test_the_stations_list_tab_selects_the_same_stations(self):
        picked = Stations.objects.filter(station_health.needs_attention_q(NOW))
        self.assertEqual(set(picked.values_list('slug', flat=True)), {'down', 'silent', 'never', 'stuck'})

    def test_shows_as_many_as_asked(self):
        rows = overview.stations_needing_attention(NOW, shown=2)
        self.assertEqual((len(rows), rows.total), (2, 4))


@override_settings(CACHES=LOCMEM_CACHE)
class ListenerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.one, cls.two = make_station('one'), make_station('two')
        with_now_playing(cls.one, listeners=10)
        with_now_playing(cls.two, listeners=50, updated=NOW - timedelta(hours=3))  # a stale count
        off = make_station('off', disabled=True)
        with_now_playing(off, listeners=7)
        for index, (active, seconds) in enumerate([(True, 5), (True, 50), (True, 300), (False, 5)]):
            ListeningSessions.objects.create(
                station=cls.one, anonymous_session_id=f'session-{index}', start_time=NOW - timedelta(hours=1),
                last_activity=NOW - timedelta(seconds=seconds), is_active=active,
            )

    def test_listening_now_adds_live_sessions_and_fresh_station_counts(self):
        now = overview.listening_now(NOW)
        self.assertEqual((now.ours, now.reported, now.total), (2, 10, 12))

    def test_listening_now_without_any_station_count_still_counts_sessions(self):
        StationsNowPlaying.objects.update(listeners=None)
        self.assertEqual(overview.listening_now(NOW).total, 2)

    def test_listeners_add_the_servers_and_hls_apart_and_together(self):
        nine = NOW.replace(hour=9)
        played(self.one, None, nine, listeners=10)
        played(self.one, None, nine + timedelta(minutes=20), listeners=30)  # one's 9:00 average: 20
        played(self.two, None, nine + timedelta(minutes=5), listeners=5)
        played(self.two, None, nine.replace(hour=10), listeners=8)
        streamed(nine, one=4)
        streamed(nine + timedelta(minutes=1), one=4, two=2)  # 9:00 on average: 5
        streamed(nine.replace(hour=11))  # recorded, nobody listening
        metric = overview.listeners(window(), NOW)
        at = [nine.replace(hour=hour) for hour in (8, 9, 10, 11)]
        self.assertEqual([dict(metric.servers)[moment] for moment in at], [0, 25, 8, 0])
        self.assertEqual([dict(metric.hls)[moment] for moment in at], [None, 5, None, 0])  # 8, 10: not recorded
        self.assertEqual([dict(metric.points)[moment] for moment in at], [0, 30, 8, 0])
        self.assertEqual(metric.value, round((30 + 8) / 2))  # the average of the hours with listeners
        self.assertIsNone(metric.previous)

    def test_listeners_in_one_query(self):
        streamed(NOW.replace(hour=9), one=4)
        with CaptureQueriesContext(connection) as queries:
            overview.listeners(window(compare='previous_period'), NOW)
        self.assertEqual(len(queries), 1)

    def test_quiet_listeners_are_zeros_and_an_unkept_period_is_unknown(self):
        quiet = overview.listeners(window(), NOW)
        self.assertEqual((quiet.value, {y for _x, y in quiet.points}, quiet.unknown), (0, {0}, False))
        self.assertEqual({y for _x, y in quiet.hls}, {None})  # nothing recorded: gaps, not zeros
        gone = overview.listeners(window(TODAY - timedelta(days=40), TODAY - timedelta(days=30), 'day'), NOW)
        self.assertEqual((gone.value, gone.unknown), (None, True))

    def test_top_stations_by_both_sources_together(self):
        three = make_station('three')
        played(self.one, None, NOW - timedelta(hours=2), listeners=10)
        played(self.one, None, NOW - timedelta(hours=1), listeners=30)
        played(self.two, None, NOW - timedelta(hours=1), listeners=40)
        for minute in range(3):
            streamed(NOW - timedelta(hours=1, minutes=minute), **{'one': 30, 'three': 6 if minute else 0})
        with CaptureQueriesContext(connection) as queries:
            tops = overview.top_stations(window())
        self.assertEqual(len(queries), 1)
        self.assertEqual([(top.title, top.average, top.servers, top.hls) for top in tops],
                         [('one', 50, 20, 30), ('two', 40, 40, 0), ('three', 4, None, 4)])
        self.assertEqual(three.pk, tops[2].pk)


@override_settings(CACHES=LOCMEM_CACHE)
class MusicTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.one, cls.two, cls.three = make_station('one'), make_station('two'), make_station('three')
        artist = Artists.objects.create(name='Artist')
        cls.hymn = Songs.objects.create(name='Hymn', artist=artist)
        cls.carol = Songs.objects.create(name='Carol', artist=artist)
        cls.jingle = Songs.objects.create(name='Station jingle')
        nine = NOW.replace(hour=9)
        played(cls.one, cls.hymn, nine)
        played(cls.one, cls.hymn, nine + timedelta(minutes=2), listeners=4, started=nine)  # the same play
        played(cls.one, cls.hymn, nine + timedelta(minutes=30))
        played(cls.two, cls.carol, nine + timedelta(minutes=10))
        played(cls.three, cls.carol, nine.replace(hour=10))
        for minute in range(5):
            played(cls.one, cls.jingle, nine.replace(hour=11) + timedelta(minutes=minute * 10))
        played(cls.two, None, nine.replace(hour=12), listeners=3)  # a song the history lost: still a play

    def test_songs_played_counts_each_start_once_per_station_known_song_or_not(self):
        metric = overview.songs_played(window(), NOW)
        points = dict(metric.points)
        nine = NOW.replace(hour=9)
        self.assertEqual([points[nine.replace(hour=hour)] for hour in (9, 10, 11, 12)], [3, 1, 5, 1])
        self.assertEqual(metric.value, 10)

    def test_top_songs_rank_by_stations_then_plays_and_leave_out_songs_without_artist(self):
        tops = overview.top_songs(window())
        self.assertEqual([(top.name, top.stations, top.plays) for top in tops], [('Carol', 2, 2), ('Hymn', 1, 2)])

    def test_new_songs_per_bucket_against_the_previous_period(self):
        Songs.objects.update(created_at=NOW - timedelta(hours=1))
        Songs.objects.filter(pk=self.jingle.pk).update(created_at=NOW - timedelta(days=1, hours=1))
        metric = overview.new_songs(window(compare='previous_period'))
        self.assertEqual((metric.value, metric.previous), (2, 1))

    def test_stations_with_song_info_per_bucket(self):
        points = dict(overview.stations_with_song_info(window(), NOW).points)
        nine = NOW.replace(hour=9)
        self.assertEqual([points[nine.replace(hour=hour)] for hour in (9, 10, 11, 12)], [2, 1, 1, 0])

    def test_history_older_than_kept_is_a_gap_and_is_not_compared(self):
        with patch.dict('os.environ', {'NOW_PLAYING_HISTORY_RETENTION_DAYS': '7'}):
            metric = overview.songs_played(window(TODAY - timedelta(days=13), TODAY, 'day', 'previous_period'), NOW)
        values = [y for _x, y in metric.points]
        self.assertEqual(values[:6], [None] * 6)  # the days before the history kept
        self.assertEqual(values[-1], 10)
        self.assertEqual((metric.compare_points, metric.previous), ([], None))


@override_settings(CACHES=LOCMEM_CACHE)
class InboxAndContentTests(TestCase):
    def test_open_messages_the_new_first_then_in_progress_the_longest_waiting_first(self):
        statuses = [ContactStatus.NEW, ContactStatus.DONE, ContactStatus.IN_PROGRESS, ContactStatus.NEW,
                    ContactStatus.SPAM, ContactStatus.IN_PROGRESS]
        for index, status in enumerate(statuses):
            message = ContactMessage.objects.create(kind='general', status=status, subject=f'Message {index}',
                                                    email=f'person{index}@example.com')
            ContactMessage.objects.filter(pk=message.pk).update(created_at=NOW - timedelta(days=10 - index))
        rows = overview.open_contact_messages(shown=3)
        self.assertEqual(([row.subject for row in rows], rows.total), (['Message 0', 'Message 3', 'Message 2'], 4))

    def test_no_open_message_is_good_news(self):
        ContactMessage.objects.create(kind='general', status=ContactStatus.DONE, subject='Answered',
                                      email='done@example.com')
        clear = overview.open_contact_messages()
        self.assertTrue(clear.all_clear)
        self.assertEqual(clear.title, 'No messages waiting')

    def test_agreements_by_status_and_to_review(self):
        for status, to_review in [(AgreementStatus.ACCEPTED, True), (AgreementStatus.ACCEPTED, False),
                                  (AgreementStatus.SENT, False), (AgreementStatus.DECLINED, False)]:
            Agreement.objects.create(status=status, to_review=to_review)
        data = overview.agreements()
        self.assertEqual(dict((status, count) for status, _label, count in data.by_status),
                         {'accepted': 2, 'opened': 0, 'sent': 1, 'not_sent': 0, 'declined': 1})
        self.assertEqual((data.total, data.to_review), (4, 1))

    def test_latest_reviews(self):
        station = make_station('reviewed')
        for index in range(3):
            Reviews.objects.create(station=station, ip_address=f'10.0.0.{index}', stars=index + 3, message=f'm{index}')
        rows = overview.latest_reviews(shown=2)
        self.assertEqual(([row.message for row in rows], rows.total), (['m2', 'm1'], 3))

    def test_app_devices_seen_in_the_window_by_platform(self):
        seen = NOW - timedelta(hours=1)
        for index, (platform, at) in enumerate([('android', seen), ('Android', seen), ('ios', seen),
                                                ('android', NOW - timedelta(days=3)), (None, seen)]):
            AppUsers.objects.create(anonymous_id=f'device-{index}', device_platform=platform, device_last_seen_at=at)
        data = overview.app_devices(window())
        self.assertEqual(sorted(data.by_platform), [('', 1), ('android', 2), ('ios', 1)])
        self.assertEqual(data.total, 4)

    def test_announcements_showing_scheduled_sent_then_the_rest(self):
        """Production's case: one showing for weeks with no end, one ended, a draft: all of them, never empty."""
        Announcement.objects.all().delete()  # the ones the migrations seed
        def make(slug, status=AnnouncementStatus.ACTIVE, **fields):
            return Announcement.objects.create(slug=slug, title=slug.title(), status=status, **fields)
        make('showing', starts_at=NOW - timedelta(days=29))
        make('ended', starts_at=NOW - timedelta(days=28), ends_at=NOW - timedelta(days=20))
        make('draft', AnnouncementStatus.DRAFT, starts_at=NOW - timedelta(days=22))
        make('later', starts_at=NOW + timedelta(days=3))
        make('soon', starts_at=NOW + timedelta(days=1), push_enabled=True, push_schedule=PushSchedule.AT_START,
             push_confirmed_at=NOW)
        for slug, days in [('old', 9), ('recent', 2)]:
            sent = make(slug, starts_at=NOW - timedelta(days=days), ends_at=NOW - timedelta(days=days - 1))
            Announcement.objects.filter(pk=sent.pk).update(
                push_sent_at=NOW - timedelta(days=days), push_sent_count=200, push_opens=30)
        rows = overview.latest_announcements(NOW, shown=6)
        self.assertEqual([(line.announcement.title, line.state) for line in rows], [
            ('Showing', 'showing'), ('Soon', 'scheduled'), ('Later', 'scheduled'), ('Recent', 'sent'),
            ('Old', 'sent'), ('Ended', 'ended')])
        self.assertEqual(rows.total, 7)
        self.assertEqual(list(rows)[3].open_rate, 15.0)

    def test_announcements_none(self):
        Announcement.objects.all().delete()
        self.assertFalse(overview.latest_announcements(NOW))


@override_settings(CACHES=LOCMEM_CACHE)
class OverviewPageTests(TestCase):
    def setUp(self):
        cache.clear()
        station = make_station('page-station')
        with_uptime(station, at=timezone.now())
        with_now_playing(station, song_started=timezone.now(), listeners=3, updated=timezone.now())
        ContactMessage.objects.create(kind='station', subject='Radio Nou', name='Ana Pop', email='ana@example.com')
        Agreement.objects.create(status=AgreementStatus.SENT)
        Reviews.objects.create(station=station, ip_address='10.0.0.1', stars=5, message='Frumos')
        self.admin = get_user_model().objects.create_superuser(email='admin@example.com', password='x')

    def fragment(self, slug):
        return self.client.get(f'/portal/ui/dashboard/{PAGE}/widgets/{slug}/', HTTP_HX_REQUEST='true')

    def test_the_home_page_is_the_overview_with_the_default_widgets(self):
        self.client.force_login(self.admin)
        response = self.client.get('/portal/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<h1 class="el-sr">Overview</h1>', html=True)
        self.assertNotContains(response, 'Site administration')
        page = response.content.decode()
        positions = [page.index(f'data-widget="{slug}"') for slug in DEFAULTS]
        self.assertEqual(positions, sorted(positions))  # in DEFAULTS' order
        self.assertNotIn('data-widget="new_songs"', page)  # in the catalogue only

    def test_every_widget_renders_with_data(self):
        self.client.force_login(self.admin)
        for widget in registered(PAGE):
            with self.subTest(widget=widget.slug):
                response = self.fragment(widget.slug)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, str(widget.title))
        self.assertContains(self.fragment('new_messages'), 'Radio Nou')
        self.assertContains(self.fragment('latest_reviews'), 'Frumos')
        self.assertContains(self.fragment('stations_attention'), '/portal/radio_crestin/stations/?view=attention')
        for slug in ('new_messages', 'latest_reviews', 'listening_now', 'stations_live', 'agreements'):
            with self.subTest(widget=slug):
                self.assertNotContains(self.fragment(slug), 'el-chart-ph')  # data: no shaded chart

    def test_every_widget_says_what_is_missing_when_empty(self):
        for model in (ContactMessage, Agreement, Reviews, Announcement, StationsNowPlaying, Stations):
            model.objects.all().delete()
        self.client.force_login(self.admin)
        for slug in ZEROS:  # nobody listening: the real card with its zeros, so the page looks live
            with self.subTest(widget=slug):
                response = self.fragment(slug)
                self.assertNotContains(response, 'el-chart-ph')
                self.assertContains(response, '<span class="el-mcard-value el-num">0</span>', html=True)
        for slug, words in ALL_CLEAR.items():  # nothing to list because all is well: a check, not a placeholder
            with self.subTest(widget=slug):
                response = self.fragment(slug)
                self.assertContains(response, 'data-all-clear')
                self.assertContains(response, words)
                self.assertNotContains(response, 'el-chart-ph')
        for widget in registered(PAGE):
            if widget.slug in ZEROS or widget.slug in ALL_CLEAR:
                continue
            with self.subTest(widget=widget.slug):
                response = self.fragment(widget.slug)
                self.assertContains(response, f'<span class="el-wcard-pill">{EMPTY_TEXTS[widget.slug]}</span>',
                                    html=True)
                self.assertNotContains(response, 'No data')
                # Under the words, a shaded chart of the widget's kind, hidden from screen readers.
                self.assertContains(response, f'<div class="el-chart-ph is-{widget.placeholder_kind()}" '
                                              'aria-hidden="true">')

    def test_a_shaded_chart_is_drawn_the_same_each_time_in_greys_only(self):
        for kind in (*PLACEHOLDER_KINDS, 'unknown'):
            with self.subTest(kind=kind):
                html = str(ChartPlaceholder(kind))
                self.assertEqual(html, str(ChartPlaceholder(kind)))
                self.assertIn(f'is-{kind if kind in PLACEHOLDER_KINDS else "line"}"', html)
                self.assertIn('aria-hidden="true"', html)
                self.assertNotIn('chart-1', html)  # no colour of real data
                self.assertNotIn('style=', html)  # the CSP: classes only
        self.assertEqual(str(ChartPlaceholder('bar')).count('<rect'), 12)
        self.assertEqual({w.slug: w.placeholder_kind() for w in registered(PAGE) if w.slug in (
            'agreements', 'app_devices', 'stations_with_song_info', 'reported_listeners', 'top_songs')},
            {'agreements': 'meter', 'app_devices': 'meter', 'stations_with_song_info': 'line',
             'reported_listeners': 'metric', 'top_songs': 'list'})

    def test_listening_now_counts_only_fresh_reports(self):
        """A local copy of production's data reads 0 listeners an hour after its last report: its counts are no
        longer fresh (FRESH_REPORT), which is the number changing, not a cache race."""
        station = Stations.objects.get(slug='page-station')
        self.client.force_login(self.admin)
        value = '<span class="el-mcard-value el-num">{}</span>'
        self.assertContains(self.fragment('listening_now'), value.format(3), html=True)
        StationsNowPlaying.objects.filter(station=station).update(updated_at=timezone.now() - timedelta(hours=2))
        cache.clear()  # what the widget kept for its NOW seconds
        self.assertContains(self.fragment('listening_now'), value.format(0), html=True)

    def test_a_widget_is_hidden_and_refused_without_its_permission(self):
        self.client.force_login(staff('inbox@example.com', 'view_contactmessage'))
        page = self.client.get('/portal/').content.decode()
        self.assertIn('data-widget="new_messages"', page)
        self.assertNotIn('data-widget="stations_live"', page)
        self.assertEqual(self.fragment('new_messages').status_code, 200)
        self.assertEqual(self.fragment('stations_live').status_code, 403)

    def test_one_query_per_widget_and_none_once_kept(self):
        self.client.force_login(self.admin)
        self.fragment('stations_live')  # warms the session's and the user's per-process lookups
        for widget in registered(PAGE):
            with self.subTest(widget=widget.slug):
                cache.clear()
                with CaptureQueriesContext(connection) as first:
                    self.fragment(widget.slug)
                with CaptureQueriesContext(connection) as kept:
                    self.fragment(widget.slug)
                self.assertEqual(len(first) - len(kept), 1, [q['sql'] for q in first])

    def test_the_attention_list_says_for_how_long_and_since_when(self):
        station = make_station('gone-quiet')
        went_down = timezone.now() - timedelta(hours=2, minutes=5)
        with_uptime(station, is_up=False, at=timezone.now(), reason='ffmpeg exited')
        StationsUptime.objects.filter(station=station).update(status_since=went_down)
        self.client.force_login(self.admin)
        response = self.fragment('stations_attention')
        self.assertContains(response, 'Down for 2 h · since')
        self.assertContains(response, f'datetime="{went_down.isoformat()}"')  # the date, with the full one on hover
        self.assertContains(response, 'ffmpeg exited')

    def test_a_new_message_shows_at_once(self):
        self.client.force_login(self.admin)
        self.assertNotContains(self.fragment('new_messages'), 'Concert')
        ContactMessage.objects.create(kind='general', subject='Concert', email='paul@example.com')
        self.assertContains(self.fragment('new_messages'), 'Concert')

    def test_open_messages_in_progress_show_and_link_to_the_inbox(self):
        """Production's case: no new message, two in progress (the sidebar's count): they show, with their state."""
        ContactMessage.objects.update(status=ContactStatus.IN_PROGRESS)
        self.client.force_login(self.admin)
        response = self.fragment('new_messages')
        self.assertContains(response, 'Radio Nou')
        self.assertContains(response, 'In progress')
        self.assertContains(response, 'href="/portal/radio_crestin/contactmessage/"')
        self.assertNotContains(response, 'el-chart-ph')

    def test_an_announcement_showing_fills_the_card(self):
        Announcement.objects.all().delete()
        Announcement.objects.create(slug='live', title='Colinde', status=AnnouncementStatus.ACTIVE,
                                    starts_at=timezone.now() - timedelta(days=29))
        self.client.force_login(self.admin)
        response = self.fragment('announcements')
        self.assertContains(response, 'Colinde')
        self.assertContains(response, 'no end date')
        self.assertContains(response, 'Showing')

    def test_the_date_range_reaches_the_period_widgets(self):
        self.client.force_login(self.admin)
        response = self.client.get(f'/portal/ui/dashboard/{PAGE}/widgets/new_songs/?start=2026-12-01&end=2026-12-03',
                                   HTTP_HX_REQUEST='true')
        self.assertContains(response, 'created_at__gte=2026-12-01&amp;created_at__lt=2026-12-04')



class KeptNumbersShapeTests(TestCase):
    """A release whose numbers change shape (DATA_SHAPE) never draws what an older one kept in the cache."""

    def test_every_dashboard_widget_keys_its_kept_numbers_by_the_data_shape(self):
        from superapp.apps.partners.dashboard_widgets import PAGE as PARTNER_PAGE

        from ..services import overview_cache

        for page in (PAGE, PARTNER_PAGE):
            widgets = registered(page)
            self.assertTrue(widgets)
            for widget in widgets:
                with self.subTest(page=page, widget=widget.slug):
                    self.assertIsNotNone(widget.version)
                    with patch.object(overview_cache, 'DATA_SHAPE', 'next'):
                        moved = widget.version()
                    self.assertNotEqual(moved, widget.version())

    def test_kept_partner_numbers_are_left_behind_when_the_shape_moves(self):
        from ..services import overview_cache

        cache.clear()
        self.assertEqual(overview_cache.kept('shape-test', 60, lambda: 'old'), 'old')
        self.assertEqual(overview_cache.kept('shape-test', 60, lambda: 'new'), 'old')
        with patch.object(overview_cache, 'DATA_SHAPE', 'next'):
            self.assertEqual(overview_cache.kept('shape-test', 60, lambda: 'new'), 'new')
