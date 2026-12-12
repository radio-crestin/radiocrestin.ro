"""Finding a station's song by its sound alone (services/fingerprint_index.py,
services/audio_identification.py): the index, the identification, and the station's metadata it stands in
for while that is missing or stale."""
import base64
import random
from datetime import timedelta
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ..models import (
    RecordingStatus, SongFingerprintBucket, SongRecording, Songs, StationsNowPlaying, StationsNowPlayingHistory,
)
from ..services import audio_identification, fingerprint_index
from .helpers import DUMMY_CACHE, make_station, report, reported_at
from .test_lyrics_worker import DELAY, ITEM, POD_KEY, noisy, packed

OTHER_SONGS = 30
LENGTH = 1600       # items: ~3.3 minutes


def recording(name, items, **extra):
    return SongRecording.objects.create(
        song=Songs.objects.create(name=name), status=RecordingStatus.DONE, fingerprint=packed(items),
        fingerprint_item_seconds=ITEM, fingerprint_delay_seconds=DELAY, duration_seconds=LENGTH * ITEM, **extra)


class Catalog(TestCase):
    """Har and OTHER_SONGS other recordings, indexed."""

    def setUp(self):
        self.rng = random.Random(5)
        self.reference = [self.rng.getrandbits(32) for _ in range(LENGTH)]
        self.har = recording('Har', self.reference, youtube_video_id='har', priority=10)
        for number in range(OTHER_SONGS):
            recording(f'Cântec {number}', [self.rng.getrandbits(32) for _ in range(LENGTH)], youtube_video_id=f'v{number}')
        fingerprint_index.upsert()


@override_settings(CACHES=DUMMY_CACHE)
class FingerprintIndexTests(Catalog):
    def test_a_window_of_a_recording_votes_for_it_where_it_is(self):
        best = fingerprint_index.candidates(noisy(self.reference[500:661], 0.1, self.rng))[0]
        self.assertEqual(best.recording_id, self.har.id)
        self.assertLessEqual(abs(best.offset - 500), fingerprint_index.VOTE_STEP)

    def test_unknown_audio_finds_nothing(self):
        self.assertEqual(fingerprint_index.candidates([self.rng.getrandbits(32) for _ in range(161)]), [])

    def test_each_fingerprint_is_indexed_once_and_again_when_it_changes(self):
        self.assertEqual(fingerprint_index.upsert(), 0)
        SongRecording.objects.filter(id=self.har.id).update(fingerprint_indexed_at=None)
        self.assertEqual(fingerprint_index.upsert(), 1)

    def test_an_emptied_index_is_built_again(self):
        # Postgres empties an unlogged table after a crash.
        SongFingerprintBucket.objects.all().delete()
        self.assertEqual(fingerprint_index.upsert(), OTHER_SONGS + 1)
        self.assertEqual(fingerprint_index.candidates(noisy(self.reference[100:261], 0.1, self.rng))[0].recording_id,
                         self.har.id)

    def test_keys_take_the_stable_bits(self):
        self.assertEqual(fingerprint_index.key_of(0), 0)
        self.assertEqual(fingerprint_index.key_of(0xFFFFFFFF), (1 << len(fingerprint_index.KEY_BITS)) - 1)
        self.assertEqual(fingerprint_index.key_of(1 << 0), 0)       # bit 0 flips often on air
        self.assertEqual(fingerprint_index.key_of(1 << 31), 1 << (len(fingerprint_index.KEY_BITS) - 1))


@override_settings(CACHES=DUMMY_CACHE)
@mock.patch.dict('os.environ', {'STREAMING_POD_API_KEY': POD_KEY})
class AudioIdentificationTests(Catalog):
    def setUp(self):
        super().setUp()
        self.station = make_station('rve-oradea')
        # 0:00 of Har's recording played 5 minutes ago on the station.
        self.zero = timezone.now().replace(microsecond=0) - timedelta(minutes=5)

    def window(self, first_item, items=None):
        items = items or noisy(self.reference[first_item:first_item + 161], 0.1, self.rng)
        start = self.zero + timedelta(seconds=DELAY + first_item * ITEM)
        return self.client.post(reverse('api_v1_pod_audio_signature'), {
            'station_slug': 'rve-oradea', 'start': start.isoformat(), 'item_seconds': ITEM, 'identify': True,
            'items': base64.b64encode(packed(items)).decode()}, content_type='application/json',
            HTTP_X_STREAMING_API_KEY=POD_KEY).json()

    def now_playing(self):
        return StationsNowPlaying.objects.select_related('song').get(station=self.station)

    def test_a_station_without_metadata_shows_the_song_its_audio_is(self):
        self.assertEqual(self.window(400), {'identify_in': audio_identification.IDENTIFY_SECONDS,
                                            'song_id': self.har.song_id})
        now_playing = self.now_playing()
        self.assertEqual(now_playing.song, self.har.song)
        self.assertLess(abs((now_playing.recording_started_at - self.zero).total_seconds()), ITEM)
        row = StationsNowPlayingHistory.objects.get(station=self.station)
        self.assertEqual((row.song_id, row.timestamp_source), (self.har.song_id, 'audio_id'))
        self.assertEqual(row.recording_started_at, now_playing.recording_started_at)

        metadata = self.client.get('/api/v1/stations-metadata', {'timestamp': int(timezone.now().timestamp())})
        station = next(s for s in metadata.json()['data']['stations_metadata'] if s['slug'] == 'rve-oradea')
        self.assertEqual(station['now_playing']['song']['name'], 'Har')
        self.assertEqual(station['now_playing']['recording_started_at'], now_playing.recording_started_at.isoformat())

    def test_later_windows_confirm_the_song_and_measure_the_rate_it_plays_at(self):
        self.window(400)
        self.assertEqual(self.window(1300)['song_id'], self.har.song_id)        # 111 s later
        self.assertAlmostEqual(self.now_playing().recording_rate, 1.0, delta=0.002)
        self.assertEqual(StationsNowPlayingHistory.objects.filter(timestamp_source='audio_id').count(), 1)

    def test_audio_not_in_the_catalog_shows_nothing(self):
        self.assertEqual(self.window(0, items=[self.rng.getrandbits(32) for _ in range(161)]),
                         {'identify_in': audio_identification.IDENTIFY_SECONDS, 'song_id': None})
        self.assertFalse(StationsNowPlaying.objects.filter(station=self.station, song__isnull=False).exists())

    def test_a_station_whose_metadata_is_fine_is_checked_now_and_then(self):
        report('rve-oradea', 'Alt cântec', started=timezone.now() - timedelta(seconds=30))
        self.assertEqual(self.window(400), {'identify_in': audio_identification.CHECK_SECONDS, 'song_id': None})
        self.assertEqual(self.now_playing().song.name, 'Alt cântec')

    def test_stale_metadata_gives_way_and_its_reports_do_not_bring_it_back(self):
        stuck_since = timezone.now() - timedelta(minutes=25)
        with reported_at(stuck_since):
            report('rve-oradea', 'Vechi', started=stuck_since)
        self.window(400)
        report('rve-oradea', 'Vechi', listeners=12)           # the station still reports the stuck title
        now_playing = self.now_playing()
        self.assertEqual((now_playing.song, now_playing.listeners), (self.har.song, 12))
        report('rve-oradea', None, listeners=13)              # or none
        self.assertEqual(self.now_playing().song, self.har.song)
        report('rve-oradea', 'Nou')                           # its metadata is back
        self.assertEqual(self.now_playing().song.name, 'Nou')

    def test_a_song_no_longer_heard_is_no_longer_shown(self):
        self.window(400)
        later = timezone.now() + audio_identification.HOLD + timedelta(seconds=30)
        noise = tuple(self.rng.getrandbits(32) for _ in range(161))
        answer = audio_identification.upsert(self.station.id, later - timedelta(seconds=20), noise, ITEM, later)
        self.assertEqual(answer['song_id'], None)
        self.assertIsNone(self.now_playing().song)
        # The audio still holds the station: a report without a title changes nothing.
        report('rve-oradea', None)
        self.assertEqual(self.now_playing().raw_data['source'], 'audio')

    def test_two_titles_of_one_upload_show_the_most_played(self):
        recording('Har (live)', self.reference, youtube_video_id='har', priority=2)
        fingerprint_index.upsert()
        self.assertEqual(self.window(400)['song_id'], self.har.song_id)

    def test_another_song_that_matches_as_well_is_not_guessed(self):
        recording('Har, alt cântec', self.reference, youtube_video_id='other')
        fingerprint_index.upsert()
        self.assertEqual(self.window(400)['song_id'], None)
