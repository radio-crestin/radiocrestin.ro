"""The lyrics worker's backend: its queue and API, lyrics from each source, music on demand, and
timing lyrics on a station from its audio (pod fingerprints matched against the recording)."""
import base64
import random
import struct
import tempfile
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.storage import FileSystemStorage
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ..models import (
    Artists, ContentCategory, LyricsSource, OnDemand, RecordingStatus, SongLyricsVersion, SongRecording, Songs,
    SongVariant, Stations,
    StationsNowPlaying, StationsNowPlayingHistory, YoutubeChannel,
)
from ..services import (
    audio_sync, fingerprint_match, on_demand, song_lyrics_versions, song_recordings, song_variants, station_metadata_delay,
    worker_files,
)
from .helpers import DUMMY_CACHE, make_station, report

WORKER_KEY = 'test-worker-key'
POD_KEY = 'test-pod-key'
ITEM = 0.1238
DELAY = 2.6
NO_TOOLBAR = {"SHOW_TOOLBAR_CALLBACK": lambda request: False}


def noisy(items, flip_share, rng):
    """`items` with about `flip_share` of their bits flipped, as another codec does."""
    out = []
    for item in items:
        mask = 0
        for bit in range(32):
            if rng.random() < flip_share:
                mask |= 1 << bit
        out.append(item ^ mask)
    return out


def packed(items):
    return struct.pack(f'<{len(items)}I', *items)


class FingerprintMatchTests(SimpleTestCase):
    def setUp(self):
        self.rng = random.Random(7)
        self.reference = [self.rng.getrandbits(32) for _ in range(2000)]

    def test_a_window_through_another_codec_is_found_at_its_item(self):
        live = noisy(self.reference[700:861], 0.12, self.rng)
        match = fingerprint_match.find(self.reference, live)
        self.assertEqual(match.offset, 700)
        self.assertLess(match.ber, 0.2)

    def test_the_search_can_be_limited_around_an_expected_place(self):
        live = noisy(self.reference[700:861], 0.05, self.rng)
        self.assertEqual(fingerprint_match.find(self.reference, live, near=650, search=100).offset, 700)
        self.assertIsNone(fingerprint_match.find(self.reference, live, near=100, search=100))

    def test_other_audio_is_not_found(self):
        live = [self.rng.getrandbits(32) for _ in range(161)]
        self.assertIsNone(fingerprint_match.find(self.reference, live))

    def test_a_chorus_heard_twice_in_the_recording_is_not_trusted(self):
        chorus = self.reference[200:361]
        reference = self.reference[:1000] + chorus + self.reference[1161:]
        self.assertIsNone(fingerprint_match.find(reference, noisy(chorus, 0.05, self.rng)))

    def test_too_few_items_are_no_evidence(self):
        self.assertIsNone(fingerprint_match.find(self.reference, self.reference[10:40]))

    def other(self, count):
        return [self.rng.getrandbits(32) for _ in range(count)]

    def test_a_window_from_before_the_song_shows_where_it_starts(self):
        # The end of the song before, then this one from its beginning.
        live = self.other(200) + noisy(self.reference[:300], 0.1, self.rng)
        placement = fingerprint_match.placed(self.reference, live)
        self.assertEqual(placement.offset, -200)
        self.assertLessEqual(abs(placement.first - 200), fingerprint_match.SECOND_ITEMS)
        self.assertTrue(placement.from_start)

    def test_an_intro_the_station_cut_is_heard_from_inside_the_recording(self):
        live = self.other(200) + noisy(self.reference[400:700], 0.1, self.rng)
        placement = fingerprint_match.placed(self.reference, live)
        self.assertEqual(placement.offset, 200)
        self.assertLessEqual(abs(placement.first - 200), fingerprint_match.SECOND_ITEMS)
        self.assertFalse(placement.from_start)

    def test_a_part_heard_twice_is_placed_by_what_comes_before_it(self):
        chorus = self.reference[300:461]
        reference = self.reference[:1000] + chorus + self.reference[1161:]
        # The newest 20 s are the chorus, found twice; the verse before it says which.
        placement = fingerprint_match.placed(reference, noisy(reference[100:461], 0.1, self.rng))
        self.assertEqual(placement.offset, 100)
        self.assertIsNone(fingerprint_match.placed(reference, noisy(chorus, 0.05, self.rng)))

    def test_another_version_of_the_song_is_not_placed(self):
        # Only every other few seconds are our recording: another take, another mix.
        live = []
        for start in range(400, 800, 40):
            live += noisy(self.reference[start:start + 20], 0.1, self.rng) + self.other(20)
        self.assertIsNone(fingerprint_match.placed(self.reference, live))


class OnDemandTests(TestCase):
    def setUp(self):
        self.artist = Artists.objects.create(name='Corul Elim')
        self.channel = YoutubeChannel.objects.create(channel_id='UC1', title='Elim')
        self.song = Songs.objects.create(name='Har', artist=self.artist)
        SongRecording.objects.create(song=self.song, channel=self.channel)

    def decide(self, song='', artist='', channel=''):
        Songs.objects.filter(pk=self.song.pk).update(on_demand=song)
        Artists.objects.filter(pk=self.artist.pk).update(on_demand=artist)
        YoutubeChannel.objects.filter(pk=self.channel.pk).update(on_demand=channel)
        on_demand.upsert(Songs.objects.filter(pk=self.song.pk))
        return Songs.objects.get(pk=self.song.pk).on_demand_available

    def test_available_when_one_approves_and_none_refuses(self):
        approved, refused = OnDemand.APPROVED, OnDemand.REFUSED
        self.assertFalse(self.decide())
        self.assertTrue(self.decide(channel=approved))
        self.assertTrue(self.decide(artist=approved))
        self.assertTrue(self.decide(song=approved))
        self.assertFalse(self.decide(song=approved, channel=refused))
        self.assertFalse(self.decide(channel=approved, artist=refused))
        self.assertFalse(self.decide(artist=approved, song=refused))

    def test_only_songs_whose_availability_changes_are_written(self):
        other = Songs.objects.create(name='Alt', artist=self.artist)
        Artists.objects.filter(pk=self.artist.pk).update(on_demand=OnDemand.APPROVED)
        songs = on_demand.songs_of_artists([self.artist])
        self.assertEqual(on_demand.upsert(songs), 2)
        self.assertEqual(on_demand.upsert(songs), 0)
        self.assertTrue(Songs.objects.get(pk=other.pk).on_demand_available)

    @override_settings(DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR, CACHES=DUMMY_CACHE)
    def test_approving_a_channel_in_the_admin_makes_its_songs_available(self):
        admin_user = get_user_model().objects.create_superuser(email='admin@example.com', password='x')
        admin_user.email_verified = timezone.now()
        admin_user.save()
        self.client.force_login(admin_user)
        response = self.client.post(reverse('admin:radio_crestin_youtubechannel_changelist'), {
            'action': 'approve_on_demand', '_selected_action': [self.channel.pk]})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Songs.objects.get(pk=self.song.pk).on_demand_available)
        self.client.post(reverse('admin:radio_crestin_artists_changelist'), {
            'action': 'refuse_on_demand', '_selected_action': [self.artist.pk]})
        self.assertFalse(Songs.objects.get(pk=self.song.pk).on_demand_available)


class LyricsVersionsTests(TestCase):
    def setUp(self):
        self.song = Songs.objects.create(name='Har', artist=Artists.objects.create(name='Elim'))

    def shown(self):
        song = Songs.objects.get(pk=self.song.pk)
        return song.lyrics_source, song.lyrics, song.synced_lyrics_on_recording

    def test_ours_then_youtube_and_never_lrclib(self):
        song_lyrics_versions.upsert(self.song, LyricsSource.LRCLIB, lyrics='din lrclib')
        self.assertEqual(self.shown(), ('', '', False))
        self.assertFalse(Songs.objects.get(pk=self.song.pk).has_lyrics)
        song_lyrics_versions.upsert(self.song, LyricsSource.YOUTUBE, lyrics='din youtube', synced_to_recording=True)
        self.assertEqual(self.shown(), ('youtube', 'din youtube', True))
        song_lyrics_versions.upsert(self.song, LyricsSource.AI, lyrics='ale noastre')
        self.assertEqual(self.shown()[:2], ('ai', 'ale noastre'))

    def test_words_that_are_not_what_is_sung_are_never_shown(self):
        song_lyrics_versions.upsert(self.song, LyricsSource.YOUTUBE, lyrics='alt cântec', matches_audio=False)
        song_lyrics_versions.upsert(self.song, LyricsSource.AI, lyrics='ale noastre', matches_audio=True)
        self.assertEqual(self.shown()[:2], ('ai', 'ale noastre'))
        SongLyricsVersion.objects.filter(source=LyricsSource.AI).update(matches_audio=False)
        song_lyrics_versions.choose(self.song)
        self.assertEqual(self.shown()[:2], ('', ''))
        self.assertFalse(Songs.objects.get(pk=self.song.pk).has_lyrics)

    def test_lyrics_typed_by_editors_are_never_replaced(self):
        Songs.objects.filter(pk=self.song.pk).update(lyrics='de la redacție', lyrics_source=LyricsSource.MANUAL,
                                                     has_lyrics=True)
        self.song.refresh_from_db()
        song_lyrics_versions.upsert(self.song, LyricsSource.AI, lyrics='ale noastre')
        self.assertEqual(self.shown()[:2], ('manual', 'de la redacție'))


@override_settings(CACHES=DUMMY_CACHE)
class SongRecordingQueueTests(TestCase):
    def setUp(self):
        self.station = make_station('rve')
        artist = Artists.objects.create(name='Elim')
        self.often = Songs.objects.create(name='Des', artist=artist)
        self.once = Songs.objects.create(name='Rar', artist=artist)
        self.jingle = Songs.objects.create(name='Jingle', artist=artist, lyrics_not_needed=True)
        now = timezone.now()
        for minutes, song in ((50, self.often), (40, self.once), (30, self.often), (20, self.jingle)):
            StationsNowPlayingHistory.objects.create(station=self.station, song=song,
                                                     timestamp=now - timedelta(minutes=minutes))

    def test_songs_played_this_week_are_queued_most_played_first(self):
        self.assertEqual(song_recordings.enqueue(), 2)
        self.assertEqual(song_recordings.enqueue(), 0)
        claimed = song_recordings.claim('gpu-1', 5)
        self.assertEqual([r.song_id for r in claimed], [self.often.id, self.once.id])
        self.assertTrue(all(r.status == RecordingStatus.PROCESSING and r.leased_by == 'gpu-1' for r in claimed))

    def test_a_held_song_is_not_given_to_another_worker_until_its_lease_ends(self):
        song_recordings.enqueue()
        song_recordings.claim('gpu-1', 1)
        self.assertEqual([r.song_id for r in song_recordings.claim('gpu-2', 5)], [self.once.id])
        SongRecording.objects.filter(song=self.often).update(leased_until=timezone.now() - timedelta(seconds=1))
        self.assertEqual([r.song_id for r in song_recordings.claim('gpu-2', 5)], [self.often.id])

    def test_an_editors_request_to_transcribe_again_comes_first(self):
        song_recordings.enqueue()
        song_recordings.reprocess([self.once])
        claimed = song_recordings.claim('gpu-1', 1)
        self.assertEqual(claimed[0].song_id, self.once.id)
        self.assertTrue(song_recordings.worker_task(claimed[0])['reprocess'])


@override_settings(CACHES=DUMMY_CACHE)
@mock.patch.dict('os.environ', {'LYRICS_WORKER_API_KEY': WORKER_KEY})
class LyricsWorkerApiTests(TestCase):
    def setUp(self):
        self.song = Songs.objects.create(name='Har', artist=Artists.objects.create(name='Elim'))
        SongRecording.objects.create(song=self.song, priority=3)
        self.headers = {'HTTP_X_LYRICS_WORKER_KEY': WORKER_KEY}

    def post(self, name, body, *args):
        return self.client.post(reverse(name, args=args), body, content_type='application/json', **self.headers)

    def claim(self):
        return self.post('api_v1_lyrics_worker_claim', {'worker': 'gpu-1', 'limit': 2}).json()['songs']

    def test_without_the_key_nothing_answers(self):
        response = self.client.post(reverse('api_v1_lyrics_worker_claim'), {}, content_type='application/json')
        self.assertEqual(response.status_code, 401)

    def test_a_claimed_song_comes_with_what_the_worker_needs(self):
        [task] = self.claim()
        categories = task.pop('categories')
        self.assertEqual(task, {
            'song_id': self.song.id, 'title': 'Har', 'artist': 'Elim', 'attempt': 1, 'reprocess': False,
            'editors_lyrics': False, 'youtube_video_id': '', 'duration_seconds': None, 'audio_url': '',
            'transcript': None,
        })
        praise = ContentCategory.objects.get(slug='praise')
        self.assertEqual(praise.name, 'Praise')
        self.assertIn({'slug': 'praise', 'name': 'Praise', 'description': praise.description}, categories)
        self.assertEqual(len(categories), ContentCategory.objects.count())

    def test_what_the_song_is_like_is_kept_and_gives_a_song_without_categories_those_that_fit(self):
        praise = ContentCategory.objects.get(slug='praise')
        details = {'kind': 'song', 'genres': ['hymn'], 'moods': ['joyful'], 'categories': ['praise', 'unknown'],
                   'summary': 'About the grace that saves.'}
        self.claim()
        self.post('api_v1_lyrics_worker_result', {'worker': 'gpu-1', 'status': 'done', 'details': details},
                  self.song.id)
        self.assertEqual(SongRecording.objects.get(song=self.song).details, details)
        self.assertEqual(list(self.song.categories.all()), [praise])

    def test_an_editors_categories_stay(self):
        christmas = ContentCategory.objects.get(slug='christmas')
        self.song.categories.set([christmas])
        self.claim()
        self.post('api_v1_lyrics_worker_result', {'worker': 'gpu-1', 'status': 'done',
                                                  'details': {'categories': ['praise']}}, self.song.id)
        self.assertEqual(list(self.song.categories.all()), [christmas])

    def test_details_that_are_not_a_description_are_not_kept(self):
        for details in (['praise'], {'summary': 'x' * 30_000}):
            self.claim()
            self.post('api_v1_lyrics_worker_result', {'worker': 'gpu-1', 'status': 'done', 'details': details},
                      self.song.id)
            self.assertEqual(SongRecording.objects.get(song=self.song).details, {})
            SongRecording.objects.filter(song=self.song).update(status=RecordingStatus.PENDING)

    def test_files_go_where_the_backend_says_and_the_result_stores_everything(self):
        self.claim()
        with tempfile.TemporaryDirectory() as folder:
            local = FileSystemStorage(location=folder)
            with mock.patch.dict(worker_files.STORAGES, {'private': lambda: local, 'public': lambda: local}):
                upload = self.post('api_v1_lyrics_worker_upload',
                                   {'worker': 'gpu-1', 'kind': 'audio', 'video_id': 'abc_DEF-123', 'extension': 'opus'},
                                   self.song.id).json()
                self.assertEqual(upload['name'], f'recordings/audio/{self.song.id}-abc_DEF-123.opus')
                put = self.client.generic('PUT', upload['url'].replace('http://testserver', ''), b'OggS audio')
                self.assertEqual(put.status_code, 200)
                self.assertEqual(local.open(upload['name']).read(), b'OggS audio')

        items = [1, 2, 3, 0xFFFFFFFF]
        result = self.post('api_v1_lyrics_worker_result', {
            'worker': 'gpu-1', 'status': 'done',
            'youtube': {'video_id': 'abc_DEF-123', 'kind': 'music_song', 'title': 'Har (Official)',
                        'duration_seconds': 201.5, 'confidence': 0.96, 'reason': 'Same title and artist',
                        'channel': {'id': 'UCelim', 'title': 'Corul Elim', 'handle': '@elim'}},
            'audio': upload['name'],
            'fingerprint': {'items': base64.b64encode(packed(items)).decode(), 'item_seconds': ITEM,
                            'delay_seconds': DELAY, 'sound_start_seconds': 0.4},
            'lyrics': [
                {'source': 'lrclib', 'lyrics': 'Alt cântec', 'matches_audio': False, 'audio_similarity': 0.1},
                {'source': 'ai', 'lyrics': 'Har, har', 'synced_lyrics': '[00:10.00] Har, har',
                 'synced_to_recording': True, 'matches_audio': True, 'language': 'ro'},
            ],
            'lrclib_published': True,
        }, self.song.id)
        self.assertEqual(result.status_code, 200, result.content)

        recording = SongRecording.objects.select_related('channel').get(song=self.song)
        self.assertEqual((recording.status, recording.leased_by), (RecordingStatus.DONE, ''))
        self.assertEqual((recording.channel.channel_id, recording.channel.handle), ('UCelim', '@elim'))
        self.assertEqual(audio_sync.items_of(bytes(recording.fingerprint)), tuple(items))
        self.assertEqual(recording.fingerprint_sound_start_seconds, 0.4)
        self.assertIsNone(recording.fingerprint_indexed_at)     # waits for the index that finds songs by sound
        self.assertIsNotNone(recording.lrclib_published_at)
        song = Songs.objects.get(pk=self.song.pk)
        self.assertEqual((song.lyrics_source, song.lyrics, song.synced_lyrics_on_recording), ('ai', 'Har, har', True))
        lyrics = self.client.get(reverse('api_v1_song_lyrics', args=[song.id])).json()
        self.assertIs(lyrics['synced_to_recording'], True)

    def test_the_song_keeps_its_resurse_crestine_page_and_only_one_there(self):
        page = 'https://www.resursecrestine.ro/cantece/101436/azi-s-a-nascut'
        self.claim()
        self.post('api_v1_lyrics_worker_result', {'worker': 'gpu-1', 'status': 'done', 'youtube': {'video_id': 'v1'},
                                                  'resurse_crestine': {'number': '101436', 'url': page}}, self.song.id)
        self.assertEqual(Songs.objects.get(pk=self.song.pk).resurse_crestine_url, page)
        SongRecording.objects.filter(song=self.song).update(status=RecordingStatus.PENDING)
        self.claim()
        self.post('api_v1_lyrics_worker_result', {'worker': 'gpu-1', 'status': 'done', 'youtube': {'video_id': 'v1'},
                                                  'resurse_crestine': {'url': 'https://evil.example/cantece/1/x'}},
                  self.song.id)
        self.assertEqual(Songs.objects.get(pk=self.song.pk).resurse_crestine_url, page)

    def test_the_transcript_is_kept_and_handed_back_with_the_song(self):
        transcript = {'video_id': 'v1', 'model': 'microsoft/mai-transcribe-2.5', 'language': 'ro', 'text': 'har har',
                      'words': [[1.0, 1.4, 'har'], [1.5, 1.9, 'har']]}
        self.claim()
        self.post('api_v1_lyrics_worker_result', {'worker': 'gpu-1', 'status': 'done', 'youtube': {'video_id': 'v1'},
                                                  'transcript': transcript}, self.song.id)
        self.assertEqual(SongRecording.objects.get(song=self.song).transcript, transcript)
        SongRecording.objects.filter(song=self.song).update(status=RecordingStatus.PENDING)
        [task] = self.claim()
        self.assertEqual(task['transcript'], transcript)

    def test_the_lyrics_parts_are_kept_and_given_to_the_apps_and_parts_that_skip_lines_are_not(self):
        parts = [{'kind': 'verse', 'first': 1, 'last': 2}, {'kind': 'chorus', 'first': 3, 'last': 4}]
        self.claim()
        self.post('api_v1_lyrics_worker_result', {'worker': 'gpu-1', 'status': 'done', 'youtube': {'video_id': 'v1'},
                                                  'lyrics': [
            {'source': 'youtube', 'lyrics': 'a\nb\nc\nd', 'matches_audio': True, 'sections': parts},
            {'source': 'lrclib', 'lyrics': 'x', 'matches_audio': False,
             'sections': [{'kind': 'verse', 'first': 2, 'last': 3}]},
        ]}, self.song.id)
        self.assertEqual(SongLyricsVersion.objects.get(song=self.song, source='lrclib').sections, [])
        song = Songs.objects.get(pk=self.song.pk)
        self.assertEqual(song.lyrics_sections, parts)
        lyrics = self.client.get(reverse('api_v1_song_lyrics', args=[song.id])).json()
        self.assertEqual(lyrics['sections'], parts)

    def test_resurse_crestines_verses_are_shown_over_the_others_with_every_words_time(self):
        words = [[['Har,', 1.0, 1.3], ['har', 1.4, None]], [['minunat', None, None]]]
        self.claim()
        self.post('api_v1_lyrics_worker_result', {'worker': 'gpu-1', 'status': 'done', 'youtube': {'video_id': 'v1'},
                                                  'lyrics': [
            {'source': 'youtube', 'lyrics': 'Har\nhar', 'matches_audio': True},
            {'source': 'resurse_crestine', 'lyrics': 'Har, har\nminunat', 'synced_lyrics': '[00:01.00]Har, har',
             'synced_to_recording': True, 'matches_audio': True, 'external_id': '4321', 'word_times': words},
            {'source': 'ai', 'lyrics': 'x', 'matches_audio': True, 'word_times': [[['x', 'soon', 2]]]},
        ]}, self.song.id)
        song = Songs.objects.get(pk=self.song.pk)
        self.assertEqual((song.lyrics_source, song.lyrics), ('resurse_crestine', 'Har, har\nminunat'))
        self.assertEqual(SongLyricsVersion.objects.get(song=song, source='resurse_crestine').word_times, words)
        self.assertEqual(SongLyricsVersion.objects.get(song=song, source='ai').word_times, [])     # not times

    def test_channel_links_and_pictures_are_kept_only_on_youtube_and_google_hosts(self):
        self.claim()
        self.post('api_v1_lyrics_worker_result', {'worker': 'gpu-1', 'status': 'done', 'youtube': {
            'video_id': 'v1', 'channel': {'id': 'UCx', 'url': 'javascript:alert(1)',
                                          'thumbnail_url': 'https://evil.example/yt3.ggpht.com.png'}}}, self.song.id)
        channel = YoutubeChannel.objects.get(channel_id='UCx')
        self.assertEqual((channel.url, channel.thumbnail_url), ('', ''))
        self.assertEqual(song_recordings.safe_url('https://yt3.ggpht.com/a=s88', song_recordings.PICTURE_HOSTS),
                         'https://yt3.ggpht.com/a=s88')

    def test_a_result_for_a_song_the_worker_does_not_hold_is_refused(self):
        response = self.post('api_v1_lyrics_worker_result', {'worker': 'gpu-1', 'status': 'done'}, self.song.id)
        self.assertEqual(response.status_code, 409)

    def test_files_named_for_another_song_are_refused(self):
        self.claim()
        response = self.post('api_v1_lyrics_worker_result', {
            'worker': 'gpu-1', 'status': 'done', 'audio': 'recordings/audio/999999-x.opus'}, self.song.id)
        self.assertEqual(response.status_code, 409)

    def test_a_song_youtube_refused_us_goes_back_to_the_queue_with_its_attempt(self):
        self.claim()
        self.post('api_v1_lyrics_worker_result', {'worker': 'gpu-1', 'status': 'retry', 'error': 'not a bot'},
                  self.song.id)
        recording = SongRecording.objects.get(song=self.song)
        self.assertEqual((recording.status, recording.attempts, recording.leased_by), (RecordingStatus.PENDING, 0, ''))
        self.assertEqual(self.claim()[0]['song_id'], self.song.id)

    def test_a_song_refused_too_often_in_a_row_fails_and_uses_its_attempt(self):
        for _ in range(song_recordings.MAX_REFUSALS):
            self.claim()
            self.post('api_v1_lyrics_worker_result', {'worker': 'gpu-1', 'status': 'retry', 'error': 'not a bot'},
                      self.song.id)
        recording = SongRecording.objects.get(song=self.song)
        self.assertEqual((recording.status, recording.attempts, recording.refusals), (RecordingStatus.FAILED, 1, 0))
        self.assertEqual(self.claim(), [])

    def test_a_finished_song_forgets_its_refusals(self):
        self.claim()
        self.post('api_v1_lyrics_worker_result', {'worker': 'gpu-1', 'status': 'retry'}, self.song.id)
        self.claim()
        self.post('api_v1_lyrics_worker_result', {'worker': 'gpu-1', 'status': 'no_match'}, self.song.id)
        self.assertEqual(SongRecording.objects.get(song=self.song).refusals, 0)

    def test_a_song_whose_upload_another_song_has_is_merged_into_it_before_anything_is_downloaded(self):
        other = Songs.objects.create(name='Har minunat', artist=Artists.objects.create(name='Corul Elim'))
        SongRecording.objects.create(song=other, status=RecordingStatus.DONE, youtube_video_id='v1')
        self.claim()
        found = self.post('api_v1_lyrics_worker_recorded', {'worker': 'gpu-1', 'video_id': 'v1'}, self.song.id).json()
        self.assertEqual(found, {'song_id': other.id})
        self.assertEqual(self.post('api_v1_lyrics_worker_recorded', {'worker': 'gpu-1', 'video_id': 'v2'},
                                   self.song.id).json(), {'song_id': None})
        response = self.post('api_v1_lyrics_worker_result', {
            'worker': 'gpu-1', 'status': 'duplicate', 'youtube': {'video_id': 'v1'}}, self.song.id)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(list(Songs.objects.all()), [other])
        self.assertEqual(song_variants.find_or_create('Har', 'Elim'), other)

    def test_only_the_worker_holding_a_song_asks_about_it(self):
        response = self.post('api_v1_lyrics_worker_recorded', {'worker': 'gpu-1', 'video_id': 'v1'}, self.song.id)
        self.assertEqual(response.status_code, 409)

    def finish(self, details, upload_title='Elim - Har'):
        self.claim()
        self.post('api_v1_lyrics_worker_result', {
            'worker': 'gpu-1', 'status': 'done', 'youtube': {'video_id': 'v1', 'title': upload_title},
            'details': {'kind': 'song', **details}}, self.song.id)
        SongRecording.objects.filter(song=self.song).update(status=RecordingStatus.PENDING)
        return Songs.objects.select_related('artist').get(pk=self.song.pk)

    def test_a_finished_song_takes_the_real_name_the_model_gave_it_when_it_only_cleans_up(self):
        self.song.name = 'har minunat (Official Video)'
        self.song.save()
        song = self.finish({'title': 'Har minunat', 'artist': 'Elim'})
        self.assertEqual((song.name, song.artist.name), ('Har minunat', 'Elim'))
        self.assertEqual(song_variants.find_or_create('har minunat (Official Video)', 'Elim'), song)

    def test_words_the_station_did_not_send_are_not_taken_even_from_the_upload(self):
        # An upload's title and channel are anyone's to write: they could rename a song into another.
        song = self.finish({'title': 'Aș dori să știe toți', 'artist': 'Elim'}, upload_title='Elim - Aș dori să știe toți')
        self.assertEqual(song.name, 'Har')
        song = self.finish({'title': 'Har', 'artist': 'Corul Elim'}, upload_title='Corul Elim - Har')
        self.assertEqual(song.artist.name, 'Elim')

    def test_a_song_an_editor_renamed_keeps_its_name(self):
        SongVariant.objects.create(key='elim|har x', song=self.song, source='editor')
        self.song.name = 'har'
        self.song.save()
        self.assertEqual(self.finish({'title': 'Har', 'artist': 'Elim'}).name, 'har')

    def test_two_songs_finished_with_the_same_upload_become_one(self):
        other = Songs.objects.create(name='Har (Live)', artist=Artists.objects.get(name='Elim'))
        SongRecording.objects.create(song=other, status=RecordingStatus.DONE, youtube_video_id='v1')
        self.claim()
        self.post('api_v1_lyrics_worker_result', {'worker': 'gpu-1', 'status': 'done',
                                                  'youtube': {'video_id': 'v1'}}, self.song.id)
        self.assertEqual(Songs.objects.count(), 1)
        self.assertEqual(SongRecording.objects.count(), 1)

    def test_not_a_song_is_marked_so(self):
        self.claim()
        self.post('api_v1_lyrics_worker_result', {'worker': 'gpu-1', 'status': 'not_a_song'}, self.song.id)
        self.assertTrue(Songs.objects.get(pk=self.song.pk).lyrics_not_needed)


@override_settings(CACHES=DUMMY_CACHE)
@mock.patch.dict('os.environ', {'STREAMING_POD_API_KEY': POD_KEY})
class AudioSyncTests(TestCase):
    """A pod's window of a song is found in its recording: the recording's 0:00 is stored."""

    def setUp(self):
        self.rng = random.Random(11)
        self.reference = [self.rng.getrandbits(32) for _ in range(1600)]
        make_station('rve')
        # Within the 45 s a pod may date a song back (services/history_timeline.py).
        self.started = timezone.now().replace(microsecond=0) - timedelta(seconds=30)
        report('rve', 'Har', started=self.started, listeners=4)
        self.song = Songs.objects.get(name='Har')
        SongRecording.objects.create(song=self.song, status=RecordingStatus.DONE, fingerprint=packed(self.reference),
                                     fingerprint_item_seconds=ITEM, fingerprint_delay_seconds=DELAY)
        # The station cut 8 s of intro: 0:00 of the recording would have played 8 s before the title.
        self.zero = self.started - timedelta(seconds=8)

    def window(self, first_item, count=161, items=None, rate=1.0, at_item=None, title_read_at=None):
        """The station's audio from item `first_item` of the recording, played `rate` times as fast;
        sent at the time item `at_item` (by default `first_item`) would play."""
        items = items or noisy(self.reference[first_item:first_item + count], 0.1, self.rng)
        start = self.zero + timedelta(seconds=(DELAY + (first_item if at_item is None else at_item) * ITEM) / rate)
        body = {'station_slug': 'rve', 'start': start.isoformat(), 'item_seconds': ITEM,
                'items': base64.b64encode(packed(items)).decode()}
        if title_read_at:
            body['title_read_at'] = title_read_at.isoformat()
        return self.client.post(reverse('api_v1_pod_audio_signature'), body, content_type='application/json',
                                HTTP_X_STREAMING_API_KEY=POD_KEY)

    def test_the_recording_start_is_measured_and_shown_to_the_apps(self):
        response = self.window(400)
        # More windows, for the rate.
        self.assertEqual(response.json(), {'want': True, 'matched': [self.song.id]})
        now_playing = StationsNowPlaying.objects.get(station__slug='rve')
        self.assertLess(abs((now_playing.recording_started_at - self.zero).total_seconds()), ITEM)
        rows = StationsNowPlayingHistory.objects.filter(station__slug='rve').order_by('timestamp')
        self.assertEqual(rows.count(), 2)
        self.assertTrue(all(row.recording_started_at == now_playing.recording_started_at for row in rows))
        self.assertEqual(rows.last().song_started_at, self.started)

        metadata = self.client.get('/api/v1/stations-metadata', {'timestamp': int(timezone.now().timestamp())})
        station = next(s for s in metadata.json()['data']['stations_metadata'] if s['slug'] == 'rve')
        self.assertEqual(station['now_playing']['recording_started_at'], now_playing.recording_started_at.isoformat())
        self.assertEqual(station['now_playing']['timestamp'], self.started.isoformat())

    def test_a_copy_the_station_plays_faster_is_timed_at_its_rate(self):
        # The station plays the recording 0.8% faster than our copy (a re-upload of "Păstorul meu").
        rate = 1.008
        self.window(400, rate=rate)
        too_soon = self.window(600, rate=rate)
        self.assertEqual(too_soon.json(), {'want': True, 'matched': []})
        response = self.window(1300, rate=rate)
        self.assertEqual(response.json(), {'want': False, 'matched': [self.song.id]})
        now_playing = StationsNowPlaying.objects.get(station__slug='rve')
        self.assertAlmostEqual(now_playing.recording_rate, rate, delta=0.002)
        self.assertLess(abs((now_playing.recording_started_at - self.zero).total_seconds()), 0.3)
        self.assertEqual(self.window(1400, rate=rate).json(), {'want': False, 'matched': []})

        metadata = self.client.get('/api/v1/stations-metadata', {'timestamp': int(timezone.now().timestamp())})
        station = next(s for s in metadata.json()['data']['stations_metadata'] if s['slug'] == 'rve')
        self.assertEqual(station['now_playing']['recording_rate'], now_playing.recording_rate)

    def test_a_window_from_before_the_title_shows_when_the_song_started(self):
        # The pods' windows reach back before the title: the song before, then this one from its
        # beginning, whose sound starts 0.5 s in.
        SongRecording.objects.update(fingerprint_sound_start_seconds=0.5)
        before = [self.rng.getrandbits(32) for _ in range(150)]
        items = before + noisy(self.reference[:250], 0.1, self.rng)
        response = self.window(-150, count=len(items), items=items)
        self.assertEqual(response.json(), {'want': True, 'matched': [self.song.id]})
        row = StationsNowPlayingHistory.objects.filter(station__slug='rve').order_by('timestamp').last()
        self.assertLess(abs((row.recording_started_at - self.zero).total_seconds()), ITEM)
        self.assertLess(abs((row.audio_started_at - (self.zero + timedelta(seconds=0.5))).total_seconds()), ITEM)

    def test_the_icy_title_s_delay_is_measured_against_the_song_s_start(self):
        # The pod read the title 7 s after the song started to be heard (sound 0.5 s into it).
        SongRecording.objects.update(fingerprint_sound_start_seconds=0.5)
        items = [self.rng.getrandbits(32) for _ in range(150)] + noisy(self.reference[:250], 0.1, self.rng)
        read_at = self.zero + timedelta(seconds=7.5)
        self.window(-150, count=len(items), items=items, title_read_at=read_at)
        rows = StationsNowPlayingHistory.objects.filter(station__slug='rve', icy_delay_seconds__isnull=False)
        self.assertTrue(rows.exists())
        self.assertAlmostEqual(rows.first().icy_delay_seconds, 7.0, delta=ITEM)

    def test_a_station_playing_another_edit_moves_0_00_to_follow_it(self):
        self.window(400)
        # 20 s later the station's copy is 10 s further on than ours would be: it left out a bar.
        skipped = 80
        response = self.window(560 + skipped, items=noisy(self.reference[560 + skipped:721 + skipped], 0.1, self.rng),
                               at_item=560)
        self.assertEqual(response.json(), {'want': True, 'matched': [self.song.id]})
        now_playing = StationsNowPlaying.objects.get(station__slug='rve')
        moved = self.zero - timedelta(seconds=skipped * ITEM)
        self.assertLess(abs((now_playing.recording_started_at - moved).total_seconds()), ITEM)
        self.assertIsNone(now_playing.recording_rate)

    def test_audio_that_is_not_the_recording_asks_for_more(self):
        response = self.window(400, items=[self.rng.getrandbits(32) for _ in range(161)])
        self.assertEqual(response.json(), {'want': True, 'matched': []})
        self.assertIsNone(StationsNowPlaying.objects.get(station__slug='rve').recording_started_at)

    def test_a_song_without_a_recording_wants_nothing(self):
        SongRecording.objects.all().delete()
        self.assertEqual(self.window(400).json(), {'want': False, 'matched': []})

    def test_the_next_song_starts_unmeasured(self):
        self.window(400)
        report('rve', 'Alt cântec', started=timezone.now(), listeners=4)
        now_playing = StationsNowPlaying.objects.get(station__slug='rve')
        self.assertEqual((now_playing.recording_started_at, now_playing.recording_rate), (None, None))

    def test_a_station_s_delay_offset_is_the_median_of_its_last_three_songs(self):
        station = Stations.objects.get(slug='rve')
        version = station.config_version
        now = timezone.now()
        for minutes, delay in ((30, -11.8), (20, -10.4), (10, -10.6)):
            StationsNowPlayingHistory.objects.create(
                station=station, song=self.song, timestamp=now - timedelta(minutes=minutes),
                song_started_at=now - timedelta(minutes=minutes), icy_delay_seconds=delay)
        self.assertEqual(station_metadata_delay.upsert(station.id), -10.6)
        station.refresh_from_db()
        self.assertEqual(station.id3_metadata_delay_offset, -10.6)
        self.assertEqual(station.config_version, version + 1)      # the pods reload it
        self.assertIsNotNone(station.id3_metadata_delay_offset_measured_at)
        # Unchanged by less than half a second: no reload.
        self.assertIsNone(station_metadata_delay.upsert(station.id))

    def test_songs_that_disagree_or_a_station_set_by_hand_keep_the_offset(self):
        self.assertIsNone(station_metadata_delay.measured_delay([-10.0, -2.0, 6.0]))
        self.assertIsNone(station_metadata_delay.measured_delay([-10.0, -9.0]))
        self.assertEqual(station_metadata_delay.measured_delay([-10.0, 6.0, -9.0]), -9.0)
        self.assertEqual(station_metadata_delay.measured_delay([40.0, 41.0, 39.0]), 30.0)
        station = Stations.objects.get(slug='rve')
        Stations.objects.filter(id=station.id).update(id3_metadata_delay_offset_auto=False)
        for minutes in (30, 20, 10):
            StationsNowPlayingHistory.objects.create(
                station=station, song=self.song, timestamp=timezone.now() - timedelta(minutes=minutes),
                song_started_at=timezone.now() - timedelta(minutes=minutes), icy_delay_seconds=-10.0)
        self.assertIsNone(station_metadata_delay.upsert(station.id))
        self.assertEqual(Stations.objects.get(id=station.id).id3_metadata_delay_offset, 0.0)

    def test_only_pods_may_send(self):
        response = self.client.post(reverse('api_v1_pod_audio_signature'), {}, content_type='application/json')
        self.assertEqual(response.status_code, 401)
