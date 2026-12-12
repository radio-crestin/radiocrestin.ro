"""Song lyrics: LRC parsing, the apps' lyrics endpoint, `has_lyrics` in the now-playing payloads,
the admin, and the LRCLIB fill-in."""
from datetime import timedelta
from unittest import mock

import requests
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ..models import (
    Artists, LyricsSource, RecordingStatus, SongRecording, Songs, StationsNowPlaying, StationsNowPlayingHistory,
)
from ..services import lrclib
from ..services.song_lyrics import parse_lrc, plain_text
from .helpers import DUMMY_CACHE, make_station

NO_TOOLBAR = {"SHOW_TOOLBAR_CALLBACK": lambda request: False}

LRC = """[ti:Cât de mare ești]
[ar:Corul Elim]
[00:12.50] Doamne, Tu ești
[00:17.2]Cât de mare ești
[00:20.00]
[00:31.123][01:05.00] Aleluia
"""


class ParseLrcTests(SimpleTestCase):
    def test_lines_come_in_time_order_with_a_chorus_at_each_of_its_times(self):
        self.assertEqual(parse_lrc(LRC), [
            {'time': 12.5, 'text': 'Doamne, Tu ești'},
            {'time': 17.2, 'text': 'Cât de mare ești'},
            {'time': 20.0, 'text': ''},
            {'time': 31.123, 'text': 'Aleluia'},
            {'time': 65.0, 'text': 'Aleluia'},
        ])

    def test_times_without_a_fraction_or_with_a_colon(self):
        self.assertEqual(parse_lrc('[01:02] Unu\n[01:03:50] Doi'), [
            {'time': 62.0, 'text': 'Unu'},
            {'time': 63.5, 'text': 'Doi'},
        ])

    def test_an_offset_makes_every_line_come_earlier(self):
        self.assertEqual(parse_lrc('[offset:+500]\n[00:10.00] Har\n[00:00.20] Început'), [
            {'time': 0.0, 'text': 'Început'},
            {'time': 9.5, 'text': 'Har'},
        ])

    def test_word_times_are_dropped(self):
        self.assertEqual(parse_lrc('[00:01.00] <00:01.00>Isus <00:01.50>trăiește'),
                         [{'time': 1.0, 'text': 'Isus trăiește'}])

    def test_text_without_times_has_no_lines(self):
        self.assertEqual(parse_lrc('Doamne, Tu ești\nCât de mare ești'), [])
        self.assertEqual(parse_lrc(''), [])

    def test_plain_text_turns_pauses_into_blank_lines(self):
        self.assertEqual(plain_text(parse_lrc(LRC)), 'Doamne, Tu ești\nCât de mare ești\n\nAleluia\nAleluia')


@override_settings(CACHES=DUMMY_CACHE, DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR)
class SongLyricsApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.artist = Artists.objects.create(name='Corul Elim')

    def song(self, **fields):
        return Songs.objects.create(name='Cât de mare ești', artist=self.artist, **fields)

    def get(self, song_id):
        return self.client.get(f'/api/v1/songs/{song_id}/lyrics/')

    def test_synced_lyrics_come_parsed_with_plain_words_from_them(self):
        song = self.song(synced_lyrics=LRC, lyrics_source=LyricsSource.LRCLIB)

        response = self.get(song.id)

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body['id'], song.id)
        self.assertEqual(body['synced'][0], {'time': 12.5, 'text': 'Doamne, Tu ești'})
        self.assertEqual(body['lyrics'], 'Doamne, Tu ești\nCât de mare ești\n\nAleluia\nAleluia')
        self.assertEqual(body['source'], 'lrclib')
        self.assertIn('max-age=3600', response['Cache-Control'])
        self.assertTrue(response['Cache-Control'].startswith('public'))

    def test_plain_lyrics_only(self):
        song = self.song(lyrics='Doamne, Tu ești\n\nAleluia', lyrics_source=LyricsSource.MANUAL)
        body = self.get(song.id).json()
        self.assertEqual(body['lyrics'], 'Doamne, Tu ești\n\nAleluia')
        self.assertIsNone(body['synced'])
        self.assertEqual(body['source'], 'manual')

    def test_a_song_without_lyrics_has_nulls(self):
        body = self.get(self.song().id).json()
        self.assertEqual(body, {'id': body['id'], 'lyrics': None, 'synced': None, 'source': None,
                                'sections': None, 'synced_to_recording': False, 'youtube_url': None})

    def test_an_unknown_song_is_404(self):
        self.assertEqual(self.get(999999).status_code, 404)

    def test_has_lyrics_follows_the_lyrics_on_every_save(self):
        song = self.song()
        self.assertFalse(song.has_lyrics)
        song.synced_lyrics = LRC
        song.save(update_fields=['synced_lyrics'])
        song.refresh_from_db()
        self.assertTrue(song.has_lyrics)
        song.synced_lyrics = '  '
        song.save()
        song.refresh_from_db()
        self.assertFalse(song.has_lyrics)

    def test_synced_lyrics_without_times_do_not_validate(self):
        song = Songs(name='x', synced_lyrics='Doamne, Tu ești')
        with self.assertRaises(ValidationError):
            song.clean()


YOUTUBE_URL = 'https://www.youtube.com/watch?v=dQw4w9WgXcQ'


@override_settings(CACHES=DUMMY_CACHE, DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR)
class HasLyricsInPayloadsTests(TestCase):
    """Additive: the song objects the apps already read say whether it has lyrics."""

    @classmethod
    def setUpTestData(cls):
        now = timezone.now()
        artist = Artists.objects.create(name='Corul Elim')
        cls.with_lyrics = Songs.objects.create(name='Cu versuri', artist=artist, lyrics='Aleluia')
        cls.without = Songs.objects.create(name='Fără versuri', artist=artist)
        SongRecording.objects.create(song=cls.with_lyrics, status=RecordingStatus.DONE, youtube_video_id='dQw4w9WgXcQ')
        SongRecording.objects.create(song=cls.without, status=RecordingStatus.FAILED, youtube_video_id='aaaaaaaaaaa')
        for slug, song in (('cu', cls.with_lyrics), ('fara', cls.without)):
            station = make_station(slug)
            station.latest_station_now_playing = StationsNowPlaying.objects.create(
                station=station, timestamp=now, song=song, raw_data={}, error=None)
            station.save()
            StationsNowPlayingHistory.objects.create(
                station=station, timestamp=now - timedelta(minutes=5), song=song)

    def test_stations_metadata(self):
        response = self.client.get('/api/v1/stations-metadata', {'timestamp': int(timezone.now().timestamp())})
        songs = {s['slug']: s['now_playing']['song'] for s in response.json()['data']['stations_metadata']}
        self.assertIs(songs['cu']['has_lyrics'], True)
        self.assertIs(songs['fara']['has_lyrics'], False)
        self.assertEqual((songs['cu']['youtube_url'], songs['fara']['youtube_url']), (YOUTUBE_URL, None))

    def test_stations(self):
        response = self.client.get('/api/v1/stations', {'timestamp': int(timezone.now().timestamp())})
        songs = {s['slug']: s['now_playing']['song'] for s in response.json()['data']['stations']}
        self.assertIs(songs['cu']['has_lyrics'], True)
        self.assertIs(songs['fara']['has_lyrics'], False)
        self.assertNotIn('lyrics', songs['cu'])
        self.assertNotIn('audio', songs['cu'])      # the makers' audio file is private
        self.assertEqual((songs['cu']['youtube_url'], songs['fara']['youtube_url']), (YOUTUBE_URL, None))

    def test_a_youtube_link_set_on_the_song_goes_before_its_recordings(self):
        Songs.objects.filter(pk=self.without.pk).update(youtube_url='https://www.youtube.com/watch?v=abcdefghijk')
        response = self.client.get('/api/v1/stations', {'timestamp': int(timezone.now().timestamp())})
        songs = {s['slug']: s['now_playing']['song'] for s in response.json()['data']['stations']}
        self.assertEqual(songs['fara']['youtube_url'], 'https://www.youtube.com/watch?v=abcdefghijk')

    def test_the_lyrics_endpoint_says_the_songs_youtube_recording(self):
        response = self.client.get(reverse('api_v1_song_lyrics', args=[self.with_lyrics.pk]))
        self.assertEqual(response.json()['youtube_url'], YOUTUBE_URL)

    def test_metadata_history(self):
        now = int(timezone.now().timestamp())
        response = self.client.get('/api/v1/stations-metadata-history', {
            'station_slug': 'cu', 'from_timestamp': now - 3600, 'to_timestamp': now})
        history = response.json()['data']['stations_metadata_history']['history']
        self.assertIs(history[0]['song']['has_lyrics'], True)
        self.assertEqual(history[0]['song']['youtube_url'], YOUTUBE_URL)


@override_settings(DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR,
                   CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
class SongAdminLyricsTests(TestCase):
    def test_lyrics_typed_in_the_admin_are_marked_manual(self):
        admin = get_user_model().objects.create_superuser(email='admin@example.com', password='x')
        self.client.force_login(admin)
        song = Songs.objects.create(name='Har', lyrics_source=LyricsSource.LRCLIB)

        response = self.client.post(reverse('admin:radio_crestin_songs_change', args=[song.id]), {
            'name': 'Har', 'lyrics': 'Har, har', 'synced_lyrics': '[00:01.00] Har, har',
        })

        self.assertEqual(response.status_code, 302, getattr(response, 'context', None)
                         and response.context.get('errors'))
        song.refresh_from_db()
        self.assertEqual(song.lyrics_source, LyricsSource.MANUAL)
        self.assertTrue(song.has_lyrics)


def lrclib_answer(status=200, **record):
    response = mock.Mock(status_code=status, text='', headers={})
    response.json.return_value = record
    return response


class LrclibFillInTests(TestCase):
    def setUp(self):
        self.artist = Artists.objects.create(name='Corul Elim')
        self.station = make_station('elim')

    def played(self, name, **fields):
        song = Songs.objects.create(name=name, artist=self.artist, **fields)
        StationsNowPlayingHistory.objects.create(station=self.station, timestamp=timezone.now(), song=song)
        return song

    @mock.patch.object(lrclib.requests.Session, 'get')
    def test_found_lyrics_are_stored(self, get):
        song = self.played('Cât de mare ești')
        get.return_value = lrclib_answer(plainLyrics='Doamne', syncedLyrics='[00:01.00] Doamne')

        counts = lrclib.fill_in(pause=0)

        self.assertEqual(counts, {'checked': 1, 'found': 1, 'unreachable': False})
        params = get.call_args.kwargs['params']
        self.assertEqual(params, {'track_name': 'Cât de mare ești', 'artist_name': 'Corul Elim'})
        self.assertIn('RadioCrestin', get.call_args.kwargs['headers']['User-Agent'])
        self.assertNotIn('Lrclib-Api-Key', get.call_args.kwargs['headers'])
        song.refresh_from_db()
        # Kept, never shown: LRCLIB's lyrics often belong to another recording than the one played.
        self.assertEqual((song.lyrics, song.synced_lyrics, song.lyrics_source, song.has_lyrics), ('', '', '', False))
        version = song.lyrics_versions.get(source=LyricsSource.LRCLIB)
        self.assertEqual((version.lyrics, version.synced_lyrics), ('Doamne', '[00:01.00] Doamne'))
        self.assertIsNotNone(song.lyrics_checked_at)

    @mock.patch.object(lrclib.requests.Session, 'get')
    def test_an_unknown_song_is_checked_and_not_asked_again_soon(self, get):
        song = self.played('Necunoscut')
        get.return_value = lrclib_answer(status=404)

        self.assertEqual(lrclib.fill_in(pause=0)['found'], 0)
        song.refresh_from_db()
        self.assertFalse(song.has_lyrics)
        self.assertIsNotNone(song.lyrics_checked_at)

        get.reset_mock()
        lrclib.fill_in(pause=0)
        get.assert_not_called()

    @mock.patch.object(lrclib.requests.Session, 'get')
    def test_our_registered_application_names_itself(self, get):
        self.played('Har')
        get.return_value = lrclib_answer(status=404)

        with mock.patch.dict('os.environ', {'LRCLIB_APP_ID': 'app-1', 'LRCLIB_API_KEY': 'lrclib_sk_x'}):
            lrclib.fill_in(pause=0)

        headers = get.call_args.kwargs['headers']
        self.assertEqual((headers['Lrclib-App-Id'], headers['Lrclib-Api-Key']), ('app-1', 'lrclib_sk_x'))

    @mock.patch.object(lrclib.requests.Session, 'get')
    def test_a_refused_application_or_a_rate_limit_stops_the_run_and_leaves_songs_unchecked(self, get):
        first = self.played('Unu')
        self.played('Doi')
        for status in (401, 429):
            get.reset_mock()
            get.return_value = lrclib_answer(status=status)

            self.assertEqual(lrclib.fill_in(pause=0), {'checked': 0, 'found': 0, 'unreachable': True})
            self.assertEqual(get.call_count, 1)
            first.refresh_from_db()
            self.assertIsNone(first.lyrics_checked_at)

    @mock.patch.object(lrclib.requests.Session, 'get')
    def test_an_instrumental_record_stores_no_lyrics_and_marks_it_not_a_song(self, get):
        song = self.played('Instrumental')
        get.return_value = lrclib_answer(instrumental=True, plainLyrics=None, syncedLyrics=None)
        lrclib.fill_in(pause=0)
        song.refresh_from_db()
        self.assertFalse(song.has_lyrics)
        self.assertTrue(song.lyrics_not_needed)

    @mock.patch.object(lrclib.requests.Session, 'get', side_effect=requests.ConnectionError('egress'))
    def test_out_of_reach_fails_quietly_and_leaves_songs_unchecked(self, get):
        first = self.played('Unu')
        self.played('Doi')

        counts = lrclib.fill_in(pause=0)

        self.assertEqual(counts, {'checked': 0, 'found': 0, 'unreachable': True})
        self.assertEqual(get.call_count, 1)
        first.refresh_from_db()
        self.assertIsNone(first.lyrics_checked_at)

    @mock.patch.object(lrclib.requests.Session, 'get')
    def test_songs_with_lyrics_not_songs_or_without_an_artist_are_not_asked_about(self, get):
        self.played('Cu versuri', lyrics='Har', lyrics_source=LyricsSource.MANUAL)
        self.played('Promo', lyrics_not_needed=True)
        Songs.objects.create(name='Fără artist')

        lrclib.fill_in(pause=0)

        get.assert_not_called()

    @mock.patch.object(lrclib.requests.Session, 'get')
    def test_songs_played_lately_come_first_then_the_catalogue_newest_first(self, get):
        old = Songs.objects.create(name='Veche', artist=self.artist)
        new = Songs.objects.create(name='Nouă', artist=self.artist)
        played = self.played('Ascultată')
        checked_lately = Songs.objects.create(name='Căutată', artist=self.artist, lyrics_checked_at=timezone.now())
        get.return_value = lrclib_answer(status=404)

        self.assertEqual([song.id for song in lrclib.songs_to_check(10)], [played.id, new.id, old.id])
        self.assertEqual([song.id for song in lrclib.songs_to_check(2)], [played.id, new.id])
        self.assertNotIn(checked_lately.id, [song.id for song in lrclib.songs_to_check(10)])

    @mock.patch.object(lrclib.requests.Session, 'get')
    def test_the_backfill_goes_batch_after_batch_with_several_requests_at_once_until_none_are_left(self, get):
        songs = [Songs.objects.create(name=f'Cântarea {index}', artist=self.artist) for index in range(7)]
        get.side_effect = lambda *args, **kwargs: (
            lrclib_answer(plainLyrics='Har') if kwargs['params']['track_name'].endswith('3')
            else lrclib_answer(status=404))

        totals = lrclib.fill_in_for(None, batch_size=3, pause=0, workers=3)

        self.assertEqual(totals, {'checked': 7, 'found': 1, 'unreachable': False})
        self.assertEqual(get.call_count, 7)
        self.assertEqual(Songs.objects.filter(lyrics_checked_at__isnull=True).count(), 0)
        self.assertEqual([song.name for song in Songs.objects.filter(lyrics_versions__source=LyricsSource.LRCLIB)],
                         ['Cântarea 3'])
        self.assertTrue(all(Songs.objects.get(id=song.id).lyrics_checked_at for song in songs))

    @mock.patch.object(lrclib.requests.Session, 'get')
    def test_the_backfill_stops_when_its_time_is_up(self, get):
        for index in range(4):
            Songs.objects.create(name=f'Cântarea {index}', artist=self.artist)
        get.return_value = lrclib_answer(status=404)

        totals = lrclib.fill_in_for(0, batch_size=2, pause=0)

        self.assertEqual(totals['checked'], 0)
        get.assert_not_called()

    @mock.patch.object(lrclib.requests.Session, 'get')
    def test_a_run_does_not_start_while_the_last_one_goes_on(self, get):
        from django.core.cache import cache
        from ..tasks.fill_in_song_lyrics import LOCK_KEY, fill_in_song_lyrics
        self.played('Har')
        get.return_value = lrclib_answer(status=404)

        cache.add(LOCK_KEY, 1, 60)
        try:
            self.assertIsNone(fill_in_song_lyrics())
            get.assert_not_called()
        finally:
            cache.delete(LOCK_KEY)
        self.assertEqual(fill_in_song_lyrics()['checked'], 1)


@override_settings(DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR,
                   CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
class SongsWithoutLyricsAdminTests(TestCase):
    """The admin list where editors type lyrics: most played songs without lyrics first."""

    def setUp(self):
        self.client.force_login(get_user_model().objects.create_superuser(email='admin@example.com', password='x'))
        self.artist = Artists.objects.create(name='Corul Elim')
        self.stations = [make_station('elim'), make_station('emanuel')]

    def played(self, name, times, days_ago=0, **fields):
        song = Songs.objects.create(name=name, artist=self.artist, **fields)
        for index in range(times):
            start = timezone.now() - timedelta(days=days_ago, hours=index)
            StationsNowPlayingHistory.objects.create(
                station=self.stations[index % 2], timestamp=start, song_started_at=start, song=song)
        # A listener-count row repeats the start of its song: not another play.
        StationsNowPlayingHistory.objects.create(
            station=self.stations[0], timestamp=start + timedelta(minutes=1), song_started_at=start, song=song)
        return song

    def listed(self, **params):
        response = self.client.get(reverse('admin:radio_crestin_songwithoutlyrics_changelist'), params)
        self.assertEqual(response.status_code, 200)
        return [(song.name, song.plays, song.station_count) for song in response.context['cl'].result_list]

    def test_most_played_first_without_songs_with_lyrics_not_songs_or_not_played_this_week(self):
        self.played('Rar', 1)
        self.played('Des', 3)
        self.played('Cu versuri', 5, lyrics='Har')
        self.played('Jingle', 5, lyrics_not_needed=True)
        self.played('Demult', 5, days_ago=8)

        self.assertEqual(self.listed(), [('Des', 3, 2), ('Rar', 1, 1)])
        self.assertEqual(self.listed(q='rar'), [('Rar', 1, 1)])

    def test_marking_not_a_song_takes_it_off_the_list(self):
        jingle = self.played('Jingle', 2)
        self.played('Har', 1)

        response = self.client.post(reverse('admin:radio_crestin_songwithoutlyrics_changelist'), {
            'action': 'mark_not_a_song', '_selected_action': [jingle.id]})

        self.assertEqual(response.status_code, 302)
        jingle.refresh_from_db()
        self.assertTrue(jingle.lyrics_not_needed)
        self.assertEqual(self.listed(), [('Har', 1, 1)])

    def test_a_viewer_who_may_not_edit_songs_cannot_mark_them(self):
        from django.contrib.auth.models import Permission
        jingle = self.played('Jingle', 1)
        viewer = get_user_model().objects.create_user(email='viewer@example.com', password='x')
        # Users count as anonymous, with no permissions, until their email is verified.
        viewer.is_staff, viewer.email_verified = True, timezone.now()
        viewer.save()
        viewer.user_permissions.add(Permission.objects.get(codename='view_songs'))
        self.client.force_login(viewer)
        # The viewer can open the list: only marking needs the right to edit songs.
        self.assertEqual(self.listed(), [('Jingle', 1, 1)])

        self.client.post(reverse('admin:radio_crestin_songwithoutlyrics_changelist'), {
            'action': 'mark_not_a_song', '_selected_action': [jingle.id]})

        jingle.refresh_from_db()
        self.assertFalse(jingle.lyrics_not_needed)

    def test_a_row_opens_the_song_form_and_its_lyrics_take_it_off_the_list(self):
        song = self.played('Har', 1)
        url = reverse('admin:radio_crestin_songwithoutlyrics_change', args=[song.id])
        self.assertEqual(self.client.get(url).status_code, 200)

        response = self.client.post(url, {'name': 'Har', 'artist': self.artist.id, 'lyrics': 'Har, har',
                                          'synced_lyrics': '', '_continue': '1'})

        self.assertEqual(response.status_code, 302, getattr(response, 'context', None)
                         and response.context.get('errors'))
        # "Save and continue" reopens the song, which has left the list.
        self.assertEqual(self.client.get(response.url).status_code, 200)
        song.refresh_from_db()
        self.assertEqual(song.lyrics_source, LyricsSource.MANUAL)
        self.assertEqual(self.listed(), [])

