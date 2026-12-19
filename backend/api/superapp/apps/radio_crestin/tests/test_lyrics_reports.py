"""Listeners' reports of wrong lyrics: the apps' endpoint and the admin list editors work through."""
import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from ..admin.lyrics_reports import open_reports_badge
from ..models import Artists, LyricsReport, LyricsReportReason, Songs
from .helpers import make_station

LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'lyrics-reports'}}
VIEW = 'superapp.apps.radio_crestin.views.lyrics_report_api'
NO_TOOLBAR = {"SHOW_TOOLBAR_CALLBACK": lambda request: False}


@override_settings(CACHES=LOCMEM, DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR)
class LyricsReportApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.song = Songs.objects.create(name='Cât de mare ești', artist=Artists.objects.create(name='Corul Elim'),
                                        lyrics='Doamne, Tu ești')
        cls.station = make_station('elim')

    def setUp(self):
        cache.clear()

    def report(self, song_id=None, ip='203.0.113.7', **fields):
        body = {'reason': 'other_song', 'device_id': 'tv-1', 'station_id': self.station.id, **fields}
        return self.client.post(f'/api/v1/songs/{song_id or self.song.id}/lyrics/report/', json.dumps(body),
                                content_type='application/json', HTTP_CF_CONNECTING_IP=ip)

    def test_a_report_is_stored_with_where_it_came_from(self):
        response = self.report(message=' Sunt de la altă melodie ', platform='apple_tv', app_version='1.6.2')

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json(), {'status': 'ok', 'created': True})
        self.assertEqual(response['Cache-Control'], 'private, no-store')
        report = LyricsReport.objects.get()
        self.assertEqual((report.song, report.station, report.reason, report.message),
                         (self.song, self.station, LyricsReportReason.OTHER_SONG, 'Sunt de la altă melodie'))
        self.assertEqual((report.device_id, report.platform, report.app_version, report.ip),
                         ('tv-1', 'apple_tv', '1.6.2', '203.0.113.7'))
        self.assertFalse(report.resolved)

    def test_the_same_device_reporting_the_song_again_replaces_its_report_and_opens_it_again(self):
        self.report()
        first = LyricsReport.objects.get()
        first.resolved = True
        first.save()

        response = self.report(reason='typos', message='')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'status': 'ok', 'created': False})
        report = LyricsReport.objects.get()
        self.assertEqual(report.reason, LyricsReportReason.TYPOS)
        self.assertFalse(report.resolved)
        self.assertIsNone(report.resolved_at)
        self.assertGreater(report.reported_at, first.reported_at)

    def test_another_device_reports_the_song_on_its_own(self):
        self.report()
        self.assertEqual(self.report(device_id='phone-2').status_code, 201)
        self.assertEqual(LyricsReport.objects.filter(song=self.song).count(), 2)

    def test_a_station_is_optional_and_one_unknown_is_left_out(self):
        self.assertEqual(self.report(station_id=None).status_code, 201)
        self.assertEqual(self.report(device_id='tv-2', station_id=999999).status_code, 201)
        self.assertEqual(list(LyricsReport.objects.values_list('station', flat=True)), [None, None])

    def test_an_unknown_song_is_not_found(self):
        self.assertEqual(self.report(song_id=999999).status_code, 404)
        self.assertFalse(LyricsReport.objects.exists())

    def test_a_bad_body_is_refused(self):
        for fields in ({'reason': 'boring'}, {'reason': None}, {'device_id': ''}, {'device_id': 7},
                       {'device_id': 'd' * 129}, {'message': 'x' * 501}, {'message': 5},
                       {'station_id': 'elim'}, {'station_id': True}):
            with self.subTest(fields=fields):
                self.assertEqual(self.report(**fields).status_code, 400)
        response = self.client.post(f'/api/v1/songs/{self.song.id}/lyrics/report/', '[1]',
                                    content_type='application/json', HTTP_CF_CONNECTING_IP='203.0.113.7')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(LyricsReport.objects.exists())

    def test_an_oversized_body_is_refused(self):
        self.assertEqual(self.report(junk='x' * 5000).status_code, 413)
        self.assertFalse(LyricsReport.objects.exists())

    def test_an_ip_over_its_budget_is_refused_and_others_are_not(self):
        with patch(f'{VIEW}.RATE_PER_IP', '2/h'):
            statuses = [self.report(device_id=f'tv-{n}').status_code for n in range(3)]
            self.assertEqual(self.report(ip='198.51.100.1', device_id='tv-9').status_code, 201)
        self.assertEqual(statuses, [201, 201, 429])

    def test_a_device_over_its_budget_is_refused(self):
        with patch(f'{VIEW}.RATE_PER_DEVICE', '2/h'):
            statuses = [self.report(ip=f'203.0.113.{n}').status_code for n in range(3)]
        self.assertEqual(statuses, [201, 200, 429])

    def test_the_website_may_ask_first(self):
        response = self.client.options(f'/api/v1/songs/{self.song.id}/lyrics/report/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Access-Control-Allow-Origin'], '*')
        self.assertIn('POST', response['Access-Control-Allow-Methods'])


@override_settings(DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR)
class LyricsReportAdminTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_superuser(email='admin@example.com', password='x'))
        artist = Artists.objects.create(name='Corul Elim')
        self.wrong = Songs.objects.create(name='Har', artist=artist, synced_lyrics='[00:01.00] Har, har')
        self.other = Songs.objects.create(name='Aleluia', artist=artist, lyrics='Aleluia')
        self.reports = [
            LyricsReport.objects.create(song=self.wrong, device_id='tv-1', reason=LyricsReportReason.OTHER_SONG),
            LyricsReport.objects.create(song=self.wrong, device_id='tv-2', reason=LyricsReportReason.TYPOS),
            LyricsReport.objects.create(song=self.other, device_id='tv-1', reason=LyricsReportReason.OTHER,
                                        resolved=True),
        ]

    def listed(self, **params):
        response = self.client.get(reverse('admin:radio_crestin_lyricsreport_changelist'), params)
        self.assertEqual(response.status_code, 200)
        return response, list(response.context['cl'].result_list)

    def test_the_list_shows_the_reports_to_check_newest_first_with_a_link_to_fix_the_song(self):
        response, listed = self.listed()

        self.assertEqual(listed, [self.reports[1], self.reports[0]])
        self.assertEqual([report.song_report_count for report in listed], [2, 2])
        self.assertContains(response, reverse('admin:radio_crestin_songs_change', args=[self.wrong.id]))
        self.assertEqual(self.listed(status='resolved')[1], [self.reports[2]])
        self.assertEqual(len(self.listed(status='all')[1]), 3)
        self.assertEqual(open_reports_badge(None), '2')

    def test_a_report_opens_with_the_lyrics_the_song_has_now(self):
        response = self.client.get(reverse('admin:radio_crestin_lyricsreport_change', args=[self.reports[0].id]))
        self.assertContains(response, '[00:01.00] Har, har')

    def test_marking_reports_resolved_stamps_them_and_takes_them_off_the_list(self):
        self.client.post(reverse('admin:radio_crestin_lyricsreport_changelist'), {
            'action': 'mark_resolved', '_selected_action': [self.reports[0].id]})

        self.reports[0].refresh_from_db()
        self.assertTrue(self.reports[0].resolved)
        self.assertIsNotNone(self.reports[0].resolved_at)
        self.assertEqual(self.listed()[1], [self.reports[1]])

    def test_a_resolved_report_saved_open_again_loses_its_stamp(self):
        report = self.reports[2]
        self.assertIsNotNone(report.resolved_at)
        report.resolved = False
        report.save(update_fields=['resolved'])
        report.refresh_from_db()
        self.assertIsNone(report.resolved_at)
