"""The catalogue and content admins on the dashboard theme: every list and record page opens, statuses read as
badges with words, each view (tab) selects its rows, the busy lists cost the same queries however many rows there
are, and the actions that change something still act only on POST."""
import os
from datetime import date, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.cache import cache
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from superapp.apps.partners.tests.helpers import PortalTestCase, station_agreement

from ..models import (
    Announcement, AnnouncementCategory, AnnouncementSettings, AppUsers, Artists, BackgroundImage, DailyVerse, Form,
    FormSubmission, ListeningSessions, Posts, Reviews, SessionRecordingConfig, SessionRecordingOverride, ShareLink,
    ShareLinkVisit, SongThumbnailChecks, Songs, Stations, StationsNowPlayingHistory,
)
from ..services import announcement_push
from .helpers import make_station

LOCMEM_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
CONFIGURED = {announcement_push.CREDENTIALS_ENV: '{"type": "service_account"}'}
SEND_DELAY = 'superapp.apps.radio_crestin.tasks.send_announcement_push.send_announcement_push.delay'


def admin_url(model, view='changelist', *args):
    return reverse(f'admin:radio_crestin_{model}_{view}', args=args)


class CatalogAdminTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.client.force_login(get_user_model().objects.create_superuser(email='admin@example.com', password='x'))
        self.station = make_station('catalog-test')

    def rows(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, url)
        return list(response.context['cl'].result_list)


@override_settings(CACHES=LOCMEM_CACHE)
class PagesOpenTests(CatalogAdminTestCase):
    """Every list and record page of the area answers 200 (synthetic rows only)."""

    def test_lists_and_record_pages_open(self):
        artist = Artists.objects.create(name='Test Artist', thumbnail_url='https://example.com/a.jpg')
        song = Songs.objects.create(name='Test Song', artist=artist)
        check = SongThumbnailChecks.objects.create(url='https://example.com/cover.jpg', is_placeholder=False)
        user = AppUsers.objects.create(anonymous_id='synthetic-device', device_platform='android')
        session = ListeningSessions.objects.create(user=user, station=self.station, start_time=timezone.now(),
                                                   last_activity=timezone.now(), anonymous_session_id='s1')
        review = Reviews.objects.create(station=self.station, song=song, ip_address='192.0.2.1', stars=4,
                                        user_identifier='synthetic', message='Test message')
        link = ShareLink.objects.create(user=user, share_id='abc123')
        visit = ShareLinkVisit.objects.create(share_link=link, visitor_ip='192.0.2.2')
        post = Posts.objects.create(title='Test post', link='https://example.com/p', published=timezone.now(),
                                    station=self.station)
        verse = DailyVerse.objects.create(reference='Test 1:1', text='Text', date=date(2031, 1, 1))
        picture = BackgroundImage.objects.create(image_url='https://example.com/bg.jpg', description='Test')
        override = SessionRecordingOverride.objects.create(device_id='synthetic-device', enabled=True)
        config, _ = SessionRecordingConfig.objects.get_or_create(pk=1)
        form = Form.objects.create(slug='test-form', title='Test form', kind='survey')
        submission = FormSubmission.objects.create(form=form, device_id='synthetic-device', answers={})
        category = AnnouncementCategory.objects.create(name='Test', slug='test', color='#336699')
        announcement = Announcement.objects.get(slug='whatsapp-versetul-zilei')
        records = {
            'songs': song, 'artists': artist, 'songthumbnailchecks': check, 'appusers': user,
            'listeningsessions': session, 'reviews': review, 'sharelink': link, 'sharelinkvisit': visit,
            'posts': post, 'dailyverse': verse, 'backgroundimage': picture, 'sessionrecordingoverride': override,
            'sessionrecordingconfig': config, 'form': form, 'formsubmission': submission,
            'announcementcategory': category, 'announcement': announcement,
        }
        for model, obj in records.items():
            with self.subTest(model=model):
                self.assertIn(self.client.get(admin_url(model)).status_code, (200, 302))  # one-row settings: 302
                self.assertEqual(self.client.get(admin_url(model, 'change', obj.pk)).status_code, 200)

    def test_one_row_settings_open_their_row(self):
        settings = AnnouncementSettings.load()
        config, _ = SessionRecordingConfig.objects.get_or_create(pk=1)
        self.assertRedirects(self.client.get(admin_url('announcementsettings')),
                             admin_url('announcementsettings', 'change', settings.pk))
        self.assertRedirects(self.client.get(admin_url('sessionrecordingconfig')),
                             admin_url('sessionrecordingconfig', 'change', config.pk))


@override_settings(CACHES=LOCMEM_CACHE)
class BadgeTests(CatalogAdminTestCase):
    """Statuses are badges with words."""

    def test_announcement_states(self):
        now = timezone.now()
        Announcement.objects.all().delete()
        for slug, status, starts, ends in [
            ('live', 'active', now - timedelta(hours=1), None),
            ('later', 'active', now + timedelta(days=1), None),
            ('over', 'active', now - timedelta(days=3), now - timedelta(days=1)),
            ('draft', 'draft', now, None),
            ('preview', 'preview', now, None),
        ]:
            Announcement.objects.create(slug=slug, title=slug.title(), status=status, starts_at=starts, ends_at=ends)
        body = self.client.get(admin_url('announcement')).content.decode()
        for word in ('Live', 'Scheduled', 'Ended', 'Draft', 'Preview'):
            self.assertIn(f'>{word}<', body)
        self.assertIn('<time datetime=', body)  # the run's dates as HTML, not escaped text
        self.assertNotIn('&lt;time', body)

    def test_review_listening_session_and_form_badges(self):
        Reviews.objects.create(station=self.station, ip_address='192.0.2.1', stars=2, verified=False)
        ListeningSessions.objects.create(station=self.station, start_time=timezone.now(),
                                         last_activity=timezone.now(), is_active=True)
        Form.objects.create(slug='closed', title='Closed form', closes_at=timezone.now() - timedelta(days=1))
        self.assertContains(self.client.get(admin_url('reviews')), '>Unverified<')
        self.assertContains(self.client.get(admin_url('listeningsessions')), '>Active<')
        self.assertContains(self.client.get(admin_url('form')), '>Closed<')

    def test_an_anonymous_devices_page_leaves_out_its_empty_rare_sections(self):
        user = AppUsers.objects.create(anonymous_id='synthetic-device')
        body = self.client.get(admin_url('appusers', 'change', user.pk)).content.decode()
        self.assertNotIn('>Verification<', body)
        self.assertNotIn('>Raw device info<', body)
        form = self.client.get(admin_url('appusers', 'change', user.pk) + '?_edit=1').content.decode()
        self.assertIn('Verification', form)

    def test_stars_are_text_without_inline_colours(self):
        Reviews.objects.create(station=self.station, ip_address='192.0.2.1', stars=3)
        body = self.client.get(admin_url('reviews')).content.decode()
        self.assertIn('★★★☆☆', body)
        self.assertIn('3 of 5', body)
        self.assertNotIn('color: #', body)


@override_settings(CACHES=LOCMEM_CACHE)
class ViewTests(CatalogAdminTestCase):
    """Each view (tab) selects its rows."""

    def test_song_views(self):
        artist = Artists.objects.create(name='A')
        covered = Songs.objects.create(name='Covered', artist=artist, thumbnail_url='https://example.com/c.jpg')
        bare = Songs.objects.create(name='Bare')
        StationsNowPlayingHistory.objects.create(station=self.station, song=covered, timestamp=timezone.now())
        self.assertEqual(self.rows(admin_url('songs') + '?view=no-cover'), [bare])
        self.assertEqual(self.rows(admin_url('songs') + '?view=no-artist'), [bare])
        self.assertEqual(self.rows(admin_url('songs') + '?view=most-played'), [covered])

    def test_announcement_views(self):
        now = timezone.now()
        Announcement.objects.all().delete()
        live = Announcement.objects.create(slug='live', title='Live', status='active', starts_at=now - timedelta(hours=1))
        later = Announcement.objects.create(slug='later', title='Later', status='active',
                                            starts_at=now + timedelta(days=1))
        draft = Announcement.objects.create(slug='draft', title='Draft', status='draft', starts_at=now)
        self.assertEqual(self.rows(admin_url('announcement') + '?view=live'), [live])
        self.assertEqual(self.rows(admin_url('announcement') + '?view=scheduled'), [later])
        self.assertEqual(self.rows(admin_url('announcement') + '?view=draft'), [draft])

    def test_people_views(self):
        registered = AppUsers.objects.create(email='person@example.invalid', anonymous_id='r1')
        anonymous = AppUsers.objects.create(anonymous_id='a1', device_last_seen_at=timezone.now(),
                                            device_fcm_token='token')
        self.assertEqual(self.rows(admin_url('appusers') + '?view=registered'), [registered])
        self.assertEqual(self.rows(admin_url('appusers') + '?view=anonymous'), [anonymous])
        self.assertEqual(self.rows(admin_url('appusers') + '?view=seen-today'), [anonymous])
        self.assertEqual(self.rows(admin_url('appusers') + '?view=push'), [anonymous])

    def test_listening_sessions_open_on_the_last_day(self):
        now = timezone.now()
        recent = ListeningSessions.objects.create(station=self.station, start_time=now, last_activity=now,
                                                  is_active=False)
        ListeningSessions.objects.create(station=self.station, start_time=now - timedelta(days=3),
                                         last_activity=now - timedelta(days=3), is_active=False)
        self.assertEqual(self.rows(admin_url('listeningsessions')), [recent])
        self.assertEqual(len(self.rows(admin_url('listeningsessions') + '?view=all')), 2)
        self.assertEqual(self.rows(admin_url('listeningsessions') + '?view=active'), [])

    def test_top_shared_puts_the_most_visited_first(self):
        users = [AppUsers.objects.create(anonymous_id=f'u{index}') for index in range(3)]
        low = ShareLink.objects.create(user=users[0], share_id='low', visit_count=1)
        high = ShareLink.objects.create(user=users[1], share_id='high', visit_count=9)
        ShareLink.objects.create(user=users[2], share_id='none', visit_count=0)
        self.assertEqual(self.rows(admin_url('sharelink') + '?view=top'), [high, low])

    def test_review_and_verse_views(self):
        low = Reviews.objects.create(station=self.station, ip_address='192.0.2.1', stars=1, message='Bad')
        Reviews.objects.create(station=self.station, ip_address='192.0.2.2', stars=5)
        self.assertEqual(self.rows(admin_url('reviews') + '?view=low'), [low])
        self.assertEqual(self.rows(admin_url('reviews') + '?view=with-message'), [low])
        DailyVerse.objects.all().delete()
        coming = DailyVerse.objects.create(reference='Coming', text='x', date=timezone.localdate() + timedelta(days=2))
        undated = DailyVerse.objects.create(reference='Undated', text='x')
        self.assertEqual(self.rows(admin_url('dailyverse') + '?view=upcoming'), [coming])
        self.assertEqual(self.rows(admin_url('dailyverse') + '?view=undated'), [undated])


@override_settings(CACHES=LOCMEM_CACHE)
class QueryCountTests(CatalogAdminTestCase):
    """The busy lists cost the same queries however many rows they show."""

    def count_queries(self, url):
        self.client.get(url)  # warms per-process caches
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(self.client.get(url).status_code, 200)
        return len(queries)

    def add_songs(self, count):
        start = Songs.objects.count()
        artists = Artists.objects.bulk_create([Artists(name=f'Artist {start + i}') for i in range(count)])
        Songs.objects.bulk_create([
            Songs(name=f'Song {start + i}', artist=artist, thumbnail_url='https://example.com/c.jpg')
            for i, artist in enumerate(artists)
        ])

    def test_songs_list(self):
        for url in (admin_url('songs'), admin_url('songs') + '?view=most-played', admin_url('artists')):
            with self.subTest(url=url):
                self.add_songs(3)
                small = self.count_queries(url)
                self.add_songs(30)
                with self.assertNumQueries(small):
                    self.client.get(url)

    def test_announcements_list(self):
        url = admin_url('announcement')
        small = self.count_queries(url)
        for index in range(15):
            Announcement.objects.create(slug=f'more-{index}', title='x', status='active',
                                        starts_at=timezone.now() - timedelta(hours=1))
        with self.assertNumQueries(small):
            self.client.get(url)


@override_settings(CACHES=LOCMEM_CACHE)
class ActionsActOnPostTests(CatalogAdminTestCase):
    """What changes something asks first and acts only on a POST that confirms."""

    def setUp(self):
        super().setUp()
        self.announcement = Announcement.objects.get(slug='whatsapp-versetul-zilei')
        self.announcement.status = 'active'
        self.announcement.starts_at = timezone.now() - timedelta(hours=1)
        self.announcement.push_enabled = True
        self.announcement.save()
        AppUsers.objects.create(anonymous_id='p1', device_platform='android', device_fcm_token='t1')
        self.push_url = admin_url('announcement', 'send_push_notification', self.announcement.pk)

    def test_push_confirmation_in_a_dialog_sends_nothing(self):
        with patch.dict(os.environ, CONFIGURED), patch(SEND_DELAY) as delay:
            dialog = self.client.get(self.push_url, headers={'HX-Request': 'true', 'X-UI-Container': 'dialog'})
            unconfirmed = self.client.post(self.push_url, {}, headers={'HX-Request': 'true',
                                                                      'X-UI-Container': 'dialog'})
        self.assertEqual(dialog.status_code, 200)
        self.assertContains(dialog, 'name="confirm" value="yes"')
        self.assertContains(dialog, 'Send now')
        self.assertEqual(unconfirmed.status_code, 422)  # the question again, as a form that wasn't sent
        self.assertContains(unconfirmed, 'name="confirm" value="yes"', status_code=422)
        delay.assert_not_called()

    def test_confirming_in_the_dialog_queues_the_send(self):
        with patch.dict(os.environ, CONFIGURED), patch(SEND_DELAY) as delay:
            response = self.client.post(self.push_url, {'confirm': 'yes'},
                                        headers={'HX-Request': 'true', 'X-UI-Container': 'dialog'})
        self.assertIn('HX-Trigger', response.headers)
        delay.assert_called_once_with(self.announcement.pk)

    def test_the_record_page_offers_push_as_its_primary_action(self):
        with patch.dict(os.environ, CONFIGURED):
            response = self.client.get(admin_url('announcement', 'change', self.announcement.pk))
        self.assertContains(response, self.push_url)
        self.assertContains(response, 'Send push notification')

    def test_rotating_the_preview_token_needs_a_confirming_post(self):
        settings = AnnouncementSettings.load()
        token = settings.preview_token
        url = admin_url('announcementsettings', 'rotate_preview_token', settings.pk)
        self.assertContains(self.client.get(url), 'name="confirm" value="yes"')
        settings.refresh_from_db()
        self.assertEqual(settings.preview_token, token)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(get_user_model().objects.get(email='admin@example.com'))
        csrf_client.get(url)
        self.assertEqual(csrf_client.post(url, {'confirm': 'yes'}).status_code, 403)
        csrf_client.post(url, {'confirm': 'yes', 'csrfmiddlewaretoken': csrf_client.cookies['csrftoken'].value})
        settings.refresh_from_db()
        self.assertNotEqual(settings.preview_token, token)

    def test_the_list_saves_its_editable_fields(self):
        DailyVerse.objects.all().delete()
        verse = DailyVerse.objects.create(reference='Test 1:1', text='x', enabled=False)
        response = self.client.post(admin_url('dailyverse'), {
            'form-TOTAL_FORMS': '1', 'form-INITIAL_FORMS': '1', 'form-0-id': str(verse.pk),
            'form-0-date': '2031-02-03', 'form-0-enabled': 'on', '_save': '1',
        })
        self.assertEqual(response.status_code, 302)
        verse.refresh_from_db()
        self.assertEqual((verse.date, verse.enabled), (date(2031, 2, 3), True))
        self.assertContains(self.client.get(admin_url('dailyverse')), 'name="_save"')


@override_settings(CACHES=LOCMEM_CACHE)
class SharedPagesTests(TestCase):
    """The Administration pages of the shared apps, on the theme."""

    def setUp(self):
        cache.clear()
        self.admin = get_user_model().objects.create_superuser(email='admin@example.com', password='x')
        self.client.force_login(self.admin)

    def test_an_uncounted_list_shows_no_fake_total(self):
        from django_celery_results.models import TaskResult

        url = reverse('admin:django_celery_results_taskresult_changelist')
        empty = self.client.get(url)
        self.assertNotContains(empty, 'el-dt-pager')  # the empty state, not an empty table
        per_page = empty.context['cl'].list_per_page
        TaskResult.objects.bulk_create([
            TaskResult(task_id=f'synthetic-{index}', task_name='example', status='FAILURE' if index else 'SUCCESS')
            for index in range(per_page + 1)
        ])
        first = self.client.get(url)
        body = first.content.decode()
        self.assertNotIn('9,999,999,999', body)
        self.assertIn(f'1 – {per_page}</p>', body)
        self.assertIn('rel="next"', body)
        last = self.client.get(url, {'p': 2}).content.decode()
        self.assertIn(f'{per_page + 1} – {per_page + 1} of {per_page + 1} results', last)
        self.assertNotIn('rel="next"', last)

    def test_task_results_read_as_badges_and_cant_be_added(self):
        from django_celery_results.models import TaskResult

        TaskResult.objects.create(task_id='synthetic-1', task_name='example', status='FAILURE')
        response = self.client.get(reverse('admin:django_celery_results_taskresult_changelist'))
        self.assertContains(response, '>Failed<')
        self.assertNotContains(response, 'Add task result')

    def test_what_the_apps_and_celery_write_has_no_new_in_the_create_menu(self):
        from django.test import RequestFactory

        from superapp.apps.admin_portal.ui import search

        request = RequestFactory().get('/portal/')
        request.user = self.admin
        offered = {str(entry.title) for _list, entry in search.creatable(request)}
        self.assertIn('New announcement', offered)  # staff do write those
        for name in ('listening session', 'review', 'app user', 'group result', 'task result', 'share link visit',
                     'form submission'):
            self.assertNotIn(f'New {name}', offered)
        for name in ('listeningsessions', 'reviews', 'appusers'):
            self.assertEqual(self.client.get(admin_url(name, 'add')).status_code, 403)
        self.assertEqual(self.client.get(reverse('admin:django_celery_results_groupresult_add')).status_code, 403)

    def _export_header(self, model, resource, fields):
        """The CSV export's first line, every given field ticked (as a crafted POST would)."""
        data = {'format': '0', 'resource': '0', **{f'{resource}_{name}': 'on' for name in fields}}
        response = self.client.post(admin_url(model, 'export'), data)
        self.assertEqual(response.status_code, 200)
        return b''.join(response.streaming_content).decode().splitlines()[0].split(',')

    def test_an_export_without_a_resource_has_only_shown_fields_and_no_secrets(self):
        AppUsers.objects.create(email='device@example.invalid', password='pbkdf2_sha256$synthetic',
                                device_fcm_token='synthetic-token', device_last_ip='192.0.2.1')
        every = [field.name for field in AppUsers._meta.concrete_fields]
        header = self._export_header('appusers', 'appusersresource', every)
        self.assertIn('email', header)
        self.assertIn('device_model', header)  # a list column
        for secret in ('password', 'device_fcm_token', 'device_last_ip', 'device_app_version_code'):
            self.assertNotIn(secret, header)  # a secret, or a field the page doesn't show
        sessions = self._export_header('listeningsessions', 'listeningsessionsresource',
                                       ['station', 'anonymous_session_id', 'ip_address'])
        self.assertIn('station', sessions)
        self.assertNotIn('anonymous_session_id', sessions)  # nor a session id

    def test_the_stations_resource_exports_no_playlist_api_key(self):
        make_station('export-test', playlist_api_key='synthetic-key')
        header = self._export_header('stations', 'stationresource', ['id', 'slug', 'playlist_api_key'])
        self.assertEqual(header[:2], ['id', 'slug'])
        self.assertNotIn('playlist_api_key', header)

    def test_an_import_without_a_resource_is_refused_and_recorded(self):
        from superapp.apps.admin_portal.audit.models import AuditEvent, Result

        page = self.client.get(admin_url('appusers'))
        self.assertNotContains(page, admin_url('appusers', 'import'))
        upload = SimpleUploadedFile('rows.csv', b'id,email,is_superuser\n,someone@example.invalid,1\n')
        response = self.client.post(admin_url('appusers', 'import'), {'format': '0', 'import_file': upload})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(AppUsers.objects.filter(email='someone@example.invalid').exists())
        event = AuditEvent.objects.get(action='data.import')
        self.assertEqual((event.result, event.details.get('refused')), (Result.DENIED, 'This list takes no import.'))
        self.assertContains(self.client.get(admin_url('stations')), admin_url('stations', 'import'))  # it names one

    def test_groups_are_on_the_theme_list(self):
        from django.contrib.auth.models import Group

        Group.objects.create(name='Editori (test)')
        response = self.client.get(reverse('admin:auth_group_changelist'))
        self.assertIn('ui/admin/change_list.html', [template.name for template in response.templates])

    def test_users_open_on_people_without_a_filter_or_the_anonymous_user(self):
        from guardian.utils import get_anonymous_user

        anonymous = get_anonymous_user()
        app_account = get_user_model().objects.create_user(email='app@example.invalid', password=None)
        app_account.anonymous_id = 'synthetic'
        app_account.save()
        url = reverse('admin:authentication_user_changelist')
        response = self.client.get(url)
        people = list(response.context['cl'].result_list)
        self.assertIn(self.admin, people)
        self.assertNotIn(anonymous, people)
        self.assertFalse(any(user.anonymous_id for user in people))
        body = response.content.decode()
        self.assertNotIn('href="/portal/authentication/user/?user_type=authenticated"', body)  # the sidebar's link
        self.assertEqual(response.context['cl'].ui_pills(), [])  # no filter shown as applied
        self.assertIn('Authenticated users', body)
        self.assertIn('class="el-dt-cell-label">Active<', body)  # a phone card says what the ✓ means
        anonymous_rows = self.client.get(url, {'user_type': 'anonymous'}).context['cl'].result_list
        self.assertEqual([user.email for user in anonymous_rows], ['app@example.invalid'])

    def test_invitations_are_called_so_and_their_state_is_a_badge(self):
        from datetime import timedelta as days

        from superapp.apps.authentication.models import Invite

        invited = get_user_model().objects.create_user(email='invited@example.invalid', password=None)
        Invite.objects.create(user=invited, email=invited.email, token_hash='0' * 64,
                              expires_at=timezone.now() + days(days=7), created_by=self.admin)
        response = self.client.get(reverse('admin:authentication_invite_changelist'))
        # Users' section (admin/people.py): "Users" above, the invitations its current tab ("Invitații" in Romanian).
        self.assertContains(response, 'href="/portal/authentication/invite/" aria-current="page">Invites</a>')
        self.assertContains(response, '>Pending<')

    def test_an_irreversible_dialog_focuses_cancel(self):
        settings = AnnouncementSettings.load()
        url = admin_url('announcementsettings', 'rotate_preview_token', settings.pk)
        dialog = self.client.get(url, headers={'HX-Request': 'true', 'X-UI-Container': 'dialog'})
        self.assertRegex(dialog.content.decode(), r'<button[^>]*data-ui-cancel data-autofocus')


@override_settings(CACHES=LOCMEM_CACHE)
class ShellAndContainerGuardsTests(TestCase):
    """admin_portal's generic guards, on our admins: containers check permission before building a form, and the
    Server-Timing header and the account's role words don't treat every staff account as the team."""

    def setUp(self):
        from django.contrib.auth.models import Permission

        cache.clear()
        self.viewer = get_user_model().objects.create_user(email='viewer@example.invalid', password='x')
        self.viewer.is_staff = True
        self.viewer.email_verified = timezone.now()
        self.viewer.save()
        self.viewer.user_permissions.add(Permission.objects.get(codename='view_songs'))
        self.client.force_login(self.viewer)

    def test_a_container_asked_without_permission_is_a_403_before_any_form(self):
        from ..admin.artists import ArtistsAdmin
        from ..admin.songs import SongsAdmin

        artist = Artists.objects.create(name='Synthetic artist')
        drawer = {'HX-Request': 'true', 'X-UI-Container': 'drawer'}
        unfold_modal = {'HX-Request': 'true', 'HX-Target': 'modal-content'}
        with patch.object(SongsAdmin, 'get_form', side_effect=AssertionError('a form was built')), \
                patch.object(ArtistsAdmin, 'get_form', side_effect=AssertionError('a form was built')):
            for headers in (drawer, unfold_modal):
                with self.subTest(headers):
                    self.assertEqual(self.client.get(admin_url('songs', 'add'), headers=headers).status_code, 403)
            change = self.client.get(admin_url('artists', 'change', artist.pk) + '?_edit=1', headers=drawer)
            self.assertEqual(change.status_code, 403)

    @override_settings(DEBUG=False)
    def test_server_timing_goes_to_superusers_only(self):
        self.assertNotIn('Server-Timing', self.client.get(admin_url('songs')))
        self.client.force_login(get_user_model().objects.create_superuser(email='root@example.invalid', password='x'))
        self.assertIn('Server-Timing', self.client.get(admin_url('songs')))

    def test_the_account_says_the_projects_word_for_its_role(self):
        page = self.client.get(admin_url('songs')).content.decode()
        self.assertIn('<span>Staff</span>', page)
        self.assertIn('<span>Admin</span>', page)
        with self.settings(SUPERAPP_ROLE_LABEL=lambda request: 'Partner' if not request.user.is_superuser else None):
            page = self.client.get(admin_url('songs')).content.decode()
        self.assertNotIn('<span>Staff</span>', page)
        self.assertEqual(page.count('<span>Partner</span>'), 2)  # under the name and under the site's


@override_settings(CACHES=LOCMEM_CACHE)
class PrimaryColumnTests(TestCase):
    """The user: "the title long enough so that the entire table is filled in, everywhere": admin_portal's table gives
    one column the room the others leave (ui/table.py primary_index), wrapped to 2 lines, the whole in its title."""

    def setUp(self):
        cache.clear()
        self.client.force_login(get_user_model().objects.create_superuser(email='root@example.invalid', password='x'))

    def primary(self, page):
        import re

        found = re.findall(r'<th scope="col" class="column-(\w+)[^"]*is-primary', page)
        return found[0] if found else None

    def test_the_name_or_the_title_takes_the_room(self):
        long = 'Un titlu de articol foarte lung, ' * 6
        Posts.objects.create(station=make_station('primary-test'), title=long.strip(), link='https://example.com/a',
                             published=timezone.now())
        Songs.objects.create(name='Synthetic song', artist=Artists.objects.create(name='Synthetic artist'))
        DailyVerse.objects.create(reference='Ioan 3:16', text='Fiindcă atât de mult a iubit Dumnezeu lumea…',
                                  date=date(2026, 12, 12))
        Reviews.objects.create(station=Stations.objects.get(slug='primary-test'), stars=5, message='Synthetic review',
                               ip_address='192.0.2.1')
        for model, column in (('posts', 'title_short'), ('songs', 'song_cell'), ('artists', 'artist_cell'),
                              ('stations', 'station_cell'), ('reviews', 'message_preview'),
                              ('dailyverse', 'text_preview')):
            with self.subTest(model):
                page = self.client.get(admin_url(model)).content.decode()
                self.assertIn('has-primary el-dt-lines-2', page)
                self.assertEqual(self.primary(page), column)
        self.assertIn(f'title="{long.strip()}"', self.client.get(admin_url('posts')).content.decode())  # whole

    def test_the_widest_lists_hide_columns_until_chosen(self):
        """The lead: no list scrolls sideways at 1440 px. The primary asks for 10rem at most (list.css), and the four
        widest lists show fewer columns by default, so they fit from 1280 px (checked in the browser)."""
        station = make_station('wide-lists')
        Reviews.objects.create(station=station, stars=5, message='Synthetic review', ip_address='192.0.2.3')
        AppUsers.objects.create(anonymous_id='synthetic-device', device_platform='android')
        self.assertTrue(Announcement.objects.exists())  # the data migration's
        hidden = {
            'stations': ('groups_cell',),
            'reviews': ('user_identifier', 'song'),
            'announcement': ('placement', 'unique_viewers_display', 'push_cell'),
            'appusers': ('device_model', 'device_country', 'created_at'),
        }
        for model, columns in hidden.items():
            page = self.client.get(admin_url(model)).content.decode()
            self.assertIn('class="column-', page)  # the theme's table, its headers named after their columns
            for column in columns:
                with self.subTest(model=model, column=column):
                    self.assertNotIn(f'class="column-{column} ', page)

    def test_an_admin_can_name_none(self):
        from ..admin.artists import ArtistsAdmin

        with patch.object(ArtistsAdmin, 'ui_primary_column', False, create=True):
            page = self.client.get(admin_url('artists')).content.decode()
        self.assertNotIn('has-primary', page)
        self.assertIsNone(self.primary(page))


class PartnerPrimaryColumnTests(PortalTestCase):
    def test_the_partners_lists_too(self):
        agreement = station_agreement('radio-primar')
        Reviews.objects.create(station=agreement.owner.stations.get(), stars=4, message='Synthetic review',
                               ip_address='192.0.2.2')
        self.client.force_login(self.ready_account(agreement).user)
        for name in ('partnerstation', 'partnerreview'):
            with self.subTest(name):
                page = self.client.get(reverse(f'admin:partners_{name}_changelist') + '?view=all')
                self.assertEqual(page.status_code, 200)
                self.assertIn('has-primary', page.content.decode())


@override_settings(CACHES=LOCMEM_CACHE)
class OnStationPageTests(TestCase):
    """The user: streams and now playing "integrated in each station directly, no need for this admin page"."""

    def setUp(self):
        cache.clear()
        self.client.force_login(get_user_model().objects.create_superuser(email='root@example.invalid', password='x'))
        self.station = make_station('on-page')

    ON_STATION = ('stationstreams', 'stationsnowplaying', 'stationsuptime', 'stationsnowplayinghistory',
                  'stationsmetadatafetch', 'stationplaylistitems', 'stationtostationgroup')

    def test_their_lists_lead_to_the_stations(self):
        for model in self.ON_STATION:
            with self.subTest(model):
                self.assertRedirects(self.client.get(admin_url(model)), admin_url('stations'),
                                     fetch_redirect_response=False)
                filtered = self.client.get(admin_url(model), {'station__id__exact': self.station.pk})
                self.assertRedirects(filtered, admin_url('stations', 'change', self.station.pk),
                                     fetch_redirect_response=False)

    def test_the_sidebar_leaves_them_out(self):
        page = self.client.get(admin_url('stations')).content.decode()
        for model in self.ON_STATION:
            self.assertNotIn(f'href="{admin_url(model)}"', page)
        self.assertIn(f'href="{admin_url("stationgroups")}"', page)  # a group isn't one station's: the section's tab
