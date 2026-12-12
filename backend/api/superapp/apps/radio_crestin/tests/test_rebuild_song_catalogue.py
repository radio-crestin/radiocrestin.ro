"""The catalogue rebuilt from what stations send (management/commands/rebuild_song_catalogue.py): every song and
artist made before is deleted, a copy kept; reviews, plays and stations stay; a song review keeps what it was
for and joins that song again once it is back (services/review_service.py rejoin_songs)."""
from io import StringIO

from django.core.management import call_command
from django.db import connection
from django.test import TestCase, override_settings
from django.utils import timezone

from ..models import (
    Artists, Reviews, Songs, SongVariant, StationsNowPlaying, StationsNowPlayingHistory,
)
from ..services import review_service
from ..services.review_service import ReviewService
from .helpers import DUMMY_CACHE, make_station
from .test_song_variants import scrape


def rebuild(*flags):
    out = StringIO()
    call_command('rebuild_song_catalogue', *flags, '--batch', '2', stdout=out)
    return out.getvalue()


def backed_up(table):
    with connection.cursor() as cursor:
        cursor.execute(f'select count(*) from catalogue_backup_20261209.{table}')
        return cursor.fetchone()[0]


def review(station, song=None, ip='10.0.0.1', stars=5):
    return Reviews.objects.create(station=station, song=song, ip_address=ip, stars=stars)


@override_settings(CACHES=DUMMY_CACHE)
class RebuildTests(TestCase):
    def setUp(self):
        self.station = make_station('radio-test')
        self.elim = Artists.objects.create(name='Elim')
        self.songs = [Songs.objects.create(name=f'Har {n}', artist=self.elim) for n in range(5)]
        SongVariant.objects.create(key='elim|har 0', song=self.songs[0], name='Har 0', artist_name='Elim')
        StationsNowPlayingHistory.objects.create(station=self.station, song=self.songs[1], timestamp=timezone.now())
        StationsNowPlaying.objects.update_or_create(station=self.station, defaults={'song': self.songs[1], 'timestamp': timezone.now(), 'raw_data': {}})
        # One listener: a station review and two song reviews, which would clash once song-less.
        review(self.station)
        review(self.station, self.songs[0])
        review(self.station, self.songs[1], stars=1)

    def test_counting_changes_nothing(self):
        rebuild()
        self.assertEqual(Songs.objects.count(), 5)
        self.assertEqual(Reviews.objects.filter(song__isnull=False).count(), 2)

    def test_songs_and_artists_go_reviews_plays_and_stations_stay(self):
        rebuild('--apply')
        self.assertEqual((Songs.objects.count(), Artists.objects.count(), SongVariant.objects.count()), (0, 0, 0))
        self.assertEqual(Reviews.objects.count(), 3)
        self.assertEqual(sorted(Reviews.objects.values_list('song_title', 'song_artist', 'stars')),
                         [('', '', 5), ('Har 0', 'Elim', 5), ('Har 1', 'Elim', 1)])
        self.assertEqual(StationsNowPlayingHistory.objects.get().song, None)
        self.assertEqual(StationsNowPlaying.objects.get(station=self.station).song, None)
        self.assertEqual((backed_up('songs'), backed_up('artists'), backed_up('song_variants'),
                          backed_up('reviews_songs'), backed_up('stations_now_playing_history_songs')),
                         (5, 1, 1, 2, 1))

    def test_a_second_run_keeps_the_songs_made_since(self):
        rebuild('--apply')
        scrape(self.station, name='Har 0', artist='Elim')
        rebuild('--apply')
        self.assertEqual(list(Songs.objects.values_list('name', 'artist__name')), [('Har 0', 'Elim')])

    def test_a_station_review_is_still_one_per_listener(self):
        rebuild('--apply')
        ReviewService.upsert(station_id=self.station.id, ip_address='10.0.0.1', stars=3)
        self.assertEqual(Reviews.objects.filter(song_title='').get().stars, 3)
        self.assertEqual(Reviews.objects.count(), 3)

    def test_a_song_review_joins_its_song_once_a_station_plays_it_again(self):
        rebuild('--apply')
        scrape(self.station, name='Har 0 (Official Video)', artist='Elim')
        self.assertEqual(review_service.rejoin_songs(), 1)
        joined = Reviews.objects.get(song__isnull=False)
        self.assertEqual((joined.song.name, joined.song_title, joined.stars), ('Har 0', '', 5))
        self.assertEqual(review_service.rejoin_songs(), 0)

    def test_a_listeners_new_review_of_the_song_stays_first(self):
        rebuild('--apply')
        scrape(self.station, name='Har 1', artist='Elim')
        song = Songs.objects.get()
        ReviewService.upsert(station_id=self.station.id, ip_address='10.0.0.1', stars=5, song_id=song.id)
        self.assertEqual(review_service.rejoin_songs(), 0)
        self.assertEqual(Reviews.objects.get(song=song).stars, 5)
        self.assertTrue(Reviews.objects.filter(song_title='Har 1', song__isnull=True).exists())


@override_settings(CACHES=DUMMY_CACHE)
class StationsSendDuringTheRebuildTests(TestCase):
    def test_a_play_and_spelling_pointing_at_an_old_song_meanwhile_do_not_stop_it(self):
        from unittest.mock import patch
        from ..management.commands.rebuild_song_catalogue import Command
        station = make_station('radio-test')
        songs = [Songs.objects.create(name=f'Har {n}', artist=Artists.objects.create(name=f'Elim {n}')) for n in range(6)]
        real = Command._delete_songs

        def delete_songs(command, last_song):
            # Between two batches a station's report points a play and a spelling at a song still to go.
            if Songs.objects.filter(pk=songs[5].pk).exists():
                StationsNowPlayingHistory.objects.create(station=station, song=songs[5], timestamp=timezone.now())
                SongVariant.objects.get_or_create(key='elim 5|har 5', defaults={'song': songs[5], 'name': 'Har 5'})
            return real(command, last_song)

        with patch.object(Command, '_delete_songs', delete_songs):
            rebuild('--apply')
        self.assertEqual((Songs.objects.count(), Artists.objects.count(), SongVariant.objects.count()), (0, 0, 0))
        self.assertTrue(all(play.song_id is None for play in StationsNowPlayingHistory.objects.all()))
