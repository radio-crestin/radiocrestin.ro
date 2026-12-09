"""One row per song: what the scrapers and the pods send is put right and found by any spelling of the song
(services/song_names.py, services/song_variants.py), duplicates are merged, and the songs made before are put
right a batch at a time."""
from django.test import TestCase, override_settings

from superapp.apps.radio_crestin_scraping.services.station_service import StationService
from superapp.apps.radio_crestin_scraping.utils.data_types import SongData, StationNowPlayingData
from ..models import (
    Artists, ContentCategory, RecordingStatus, Reviews, SongLyricsVersion, SongRecording, Songs, SongVariant,
    StationsNowPlayingHistory,
)
from ..services import song_variants
from .helpers import DUMMY_CACHE, make_station, report


def scrape(station, name=None, artist=None, raw_title=None, thumbnail_url=None):
    """What a Celery scraper sends."""
    StationService.upsert_station_now_playing(station.id, StationNowPlayingData(current_song=SongData(
        raw_title=raw_title, name=name, artist=artist, thumbnail_url=thumbnail_url)))


def songs():
    return sorted((song.artist.name if song.artist else None, song.name)
                  for song in Songs.objects.select_related('artist'))


@override_settings(CACHES=DUMMY_CACHE)
class StationsSendTests(TestCase):
    def setUp(self):
        self.station = make_station('radio-test')
        self.pod_station = make_station('radio-pod')

    def test_the_artist_inside_a_title_becomes_the_artist(self):
        scrape(self.station, name='Adriana Stoica- Du te la El la cruce', raw_title='Adriana Stoica- Du te la El la cruce')
        report('radio-pod', 'Coca Saroni-Ești pregătit să zbori', artist='')
        self.assertEqual(songs(), [('Adriana Stoica', 'Du te la El la cruce'), ('Coca Saroni', 'Ești pregătit să zbori')])

    def test_a_title_writes_isus_and_both_spellings_are_one_song(self):
        report('radio-pod', 'Iisuse, Tu ești viața mea', artist='Grupul Elim')
        report('radio-pod', 'Isuse, Tu esti viata mea', artist='Grupul Elim')
        self.assertEqual(songs(), [('Grupul Elim', 'Isuse, Tu ești viața mea')])
        self.assertEqual(song_variants.key_of('IISUS E DOMN', 'Elim'), song_variants.key_of('Isus e Domn', 'Elim'))

    def test_a_clock_time_as_the_artist_is_dropped_and_the_song_in_the_title_found(self):
        report('radio-pod', 'GABI_ILUT - Dragoste_de_Tata (03:45)', artist='22:59')
        report('radio-pod', 'GABI_ILUT - Dragoste_de_Tata (03:45)', artist='23:04')
        self.assertEqual(songs(), [('GABI ILUT', 'Dragoste de Tata')])

    def test_every_spelling_of_a_song_is_the_same_song_and_keeps_what_was_sent_and_by_whom(self):
        scrape(self.station, name='Slava pentru imparat', artist='Alin si Emima Timofte',
               raw_title='Alin si Emima Timofte - Slava pentru imparat')
        for title, artist in [('Slavă pentru Împărat', 'Alin și Emima Timofte'),
                              ('Slava pentru imparat (Official Video)', 'Alin & Emima Timofte'),
                              ('17. Slava pentru imparat', 'Emima si Alin Timofte'),
                              ('Slava pentru imparat (feat. TB Music)', 'Alin si Emima Timofte')]:
            report('radio-pod', title, artist=artist)
        self.assertEqual(songs(), [('Alin si Emima Timofte', 'Slava pentru imparat')])
        first = SongVariant.objects.order_by('id').first()
        self.assertEqual((first.station_id, first.source, first.raw_title),
                         (self.station.id, 'scraper', 'Alin si Emima Timofte - Slava pentru imparat'))
        # A spelling with a key of its own is kept, with what the pod sent.
        pod_variant = SongVariant.objects.get(raw_name='17. Slava pentru imparat')
        self.assertEqual((pod_variant.station_id, pod_variant.source, pod_variant.raw_artist, pod_variant.raw_title),
                         (self.pod_station.id, 'pod', 'Emima si Alin Timofte',
                          'Emima si Alin Timofte - 17. Slava pentru imparat'))

    def test_a_spelling_seen_before_is_found_with_one_query(self):
        report('radio-pod', 'Har minunat', artist='Elim')
        with self.assertNumQueries(1):
            song_variants.find_or_create('Har minunat', 'Elim')

    def test_a_known_artist_sent_as_the_title_is_swapped_back(self):
        artist = Artists.objects.create(name='Betel Worship Cluj')
        for number in range(song_variants.KNOWN_ARTIST_SONGS):
            Songs.objects.create(name=f'Cantarea {number}', artist=artist)
        report('radio-pod', 'Betel Worship Cluj', artist='Tu esti bun')
        self.assertTrue(Songs.objects.filter(name='Tu esti bun', artist=artist).exists())

    def test_a_song_keeps_its_cover_when_another_station_sends_its_own(self):
        report('radio-pod', 'Har', artist='Elim', thumbnail_url='https://covers.example/a.jpg')
        scrape(self.station, name='Har', artist='Elim', thumbnail_url='https://covers.example/b.jpg')
        self.assertEqual(Songs.objects.get().thumbnail_url, 'https://covers.example/a.jpg')


@override_settings(CACHES=DUMMY_CACHE)
class MergeTests(TestCase):
    def setUp(self):
        self.station = make_station('radio-test')
        artist = Artists.objects.create(name='Elim')
        self.kept = Songs.objects.create(name='Har', artist=artist)
        self.duplicate = Songs.objects.create(name='Har (Live)', artist=artist, thumbnail_url='https://c/x.jpg')
        song_variants.remember(self.duplicate, 'Har (Live)', 'Elim')

    def test_a_duplicates_plays_reviews_lyrics_recording_categories_and_spellings_go_to_the_song_kept(self):
        StationsNowPlayingHistory.objects.create(station=self.station, song=self.duplicate, timestamp='2026-12-09T10:00Z')
        Reviews.objects.create(station=self.station, song=self.duplicate, stars=5, ip_address='1.2.3.4')
        SongLyricsVersion.objects.create(song=self.duplicate, source='lrclib', lyrics='Har, har')
        SongRecording.objects.create(song=self.duplicate, status=RecordingStatus.DONE, youtube_video_id='v1')
        self.duplicate.categories.set([ContentCategory.objects.get(slug='praise')])
        page = 'https://www.resursecrestine.ro/cantece/4321/har'
        Songs.objects.filter(pk=self.duplicate.pk).update(resurse_crestine_url=page)
        self.duplicate.refresh_from_db()

        duplicate_id = self.duplicate.pk
        song_variants.merge(self.duplicate, self.kept)

        self.assertFalse(Songs.objects.filter(pk=duplicate_id).exists())
        self.assertEqual(Songs.objects.get(pk=self.kept.pk).resurse_crestine_url, page)
        self.assertEqual(StationsNowPlayingHistory.objects.get().song_id, self.kept.pk)
        self.assertEqual(Reviews.objects.get().song_id, self.kept.pk)
        self.assertEqual(SongRecording.objects.get().song_id, self.kept.pk)
        self.kept.refresh_from_db()
        self.assertEqual((self.kept.lyrics, self.kept.lyrics_source, self.kept.thumbnail_url),
                         ('Har, har', 'lrclib', 'https://c/x.jpg'))
        self.assertEqual(list(self.kept.categories.values_list('slug', flat=True)), ['praise'])
        self.assertEqual(song_variants.find_or_create('Har (Live)', 'Elim'), self.kept)
        self.assertEqual(SongVariant.objects.get(song=self.kept).merged_song_id, duplicate_id)

    def test_the_song_with_the_better_recording_is_kept(self):
        SongRecording.objects.create(song=self.duplicate, status=RecordingStatus.DONE, youtube_video_id='v1')
        SongRecording.objects.create(song=self.kept, status=RecordingStatus.NO_MATCH)
        self.assertEqual(song_variants.keeper(self.kept, self.duplicate), (self.duplicate, self.kept))

    def test_a_rename_to_a_songs_name_merges_the_two_and_the_old_spelling_still_finds_it(self):
        renamed = song_variants.rename(self.duplicate, 'Har', 'Elim', song_variants.Sent(source='worker'))
        self.assertEqual(renamed, self.kept)
        self.assertEqual(Songs.objects.count(), 1)
        self.assertEqual(song_variants.find_or_create('Har (Live)', 'Elim'), self.kept)

    def test_a_rename_gives_the_song_its_real_name(self):
        scraped = Artists.objects.create(name='Catalin si Ramona Lup', dirty_metadata=True)
        song = Songs.objects.create(name='Iti cantam Aleluia', artist=scraped)
        song_variants.rename(song, 'Îți cântăm Aleluia', 'Cătălin & Ramona Lup', song_variants.Sent(source='worker'))
        song.refresh_from_db()
        self.assertEqual((song.name, song.artist.name), ('Îți cântăm Aleluia', 'Cătălin & Ramona Lup'))
        self.assertEqual(song_variants.find_or_create('Iti cantam Aleluia', 'Catalin si Ramona Lup'), song)


@override_settings(CACHES=DUMMY_CACHE)
class SongsMadeBeforeTests(TestCase):
    def test_they_are_put_right_and_merged_a_batch_at_a_time(self):
        gabi = Artists.objects.create(name='GABI ILUT')
        clean = Songs.objects.create(name='Dragoste de Tata', artist=gabi)
        clock = Artists.objects.create(name='22:59')
        junk = [Songs.objects.create(name='GABI_ILUT - Dragoste_de_Tata (03:45)', artist=clock),
                Songs.objects.create(name='GABI ILUT - Dragoste de Tata (03:45)', artist=Artists.objects.create(name='08:14'))]
        inside = Songs.objects.create(name='Adriana Stoica- Du te la El la cruce')
        StationsNowPlayingHistory.objects.create(station=make_station('radio-test'), song=junk[0],
                                                 timestamp='2026-12-09T10:00Z')

        self.assertEqual(song_variants.upsert(limit=2), 2)
        self.assertEqual(song_variants.upsert(), 2)
        self.assertEqual(song_variants.upsert(), 0)

        self.assertEqual(songs(), [('Adriana Stoica', 'Du te la El la cruce'), ('GABI ILUT', 'Dragoste de Tata')])
        self.assertEqual(StationsNowPlayingHistory.objects.get().song_id, clean.pk)
        inside.refresh_from_db()
        self.assertEqual(inside.name, 'Du te la El la cruce')
        self.assertEqual(song_variants.find_or_create('GABI_ILUT - Dragoste_de_Tata (03:45)', '21:00'), clean)


@override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}},
                   DEBUG_TOOLBAR_CONFIG={"SHOW_TOOLBAR_CALLBACK": lambda request: False})
class AdminTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        self.client.force_login(get_user_model().objects.create_superuser(email='admin@example.com', password='x'))
        make_station('radio-pod')

    def test_a_song_shows_how_stations_write_it_and_variants_can_be_searched(self):
        from django.urls import reverse
        report('radio-pod', 'Adriana Stoica- Du te la El la cruce', artist='')
        song = Songs.objects.get()
        page = self.client.get(reverse('admin:radio_crestin_songs_change', args=[song.pk]))
        self.assertContains(page, 'Adriana Stoica- Du te la El la cruce')
        found = self.client.get(reverse('admin:radio_crestin_songvariant_changelist'), {'q': 'Stoica-'})
        self.assertContains(found, 'Du te la El la cruce')

    def test_a_song_renamed_by_an_editor_is_still_found_by_its_old_spelling(self):
        from django.urls import reverse
        report('radio-pod', 'Du te la El la cruce', artist='Adriana Stoica')
        song = Songs.objects.select_related('artist').get()
        response = self.client.post(reverse('admin:radio_crestin_songs_change', args=[song.pk]), {
            'name': 'Du-te la El la cruce', 'artist': song.artist_id, 'lyrics': '', 'synced_lyrics': '',
            'on_demand': '', 'categories': []})
        self.assertEqual(response.status_code, 302, getattr(response, 'context', None) and response.context.get('errors'))
        self.assertEqual(song_variants.find_or_create('Du te la El la cruce', 'Adriana Stoica'), song)


@override_settings(CACHES=DUMMY_CACHE)
class ArtistTests(TestCase):
    def test_artists_written_differently_become_one_named_as_the_rules_write_it(self):
        ugly = Artists.objects.create(name='Sunny Tranca ,Cristina Chirigut și RPC Kid', dirty_metadata=True)
        same = Artists.objects.create(name='Sunny Tranca, Cristina Chirigut si RPC Kid', dirty_metadata=True)
        Songs.objects.create(name='E sărbătoare', artist=ugly)
        Songs.objects.create(name='E sarbatoare', artist=same)
        Songs.objects.create(name='Colind', artist=same)
        Artists.objects.filter(pk__in=[ugly.pk, same.pk]).update(key='')     # made before keys

        song_variants.upsert()

        self.assertEqual(list(Artists.objects.values_list('name', flat=True)),
                         ['Sunny Tranca, Cristina Chirigut si RPC Kid'])
        self.assertEqual(songs(), [('Sunny Tranca, Cristina Chirigut si RPC Kid', 'Colind'),
                                   ('Sunny Tranca, Cristina Chirigut si RPC Kid', 'E sărbătoare')])

    def test_an_artist_an_editor_touched_is_the_one_kept(self):
        editors = Artists.objects.create(name='Alin si Emima Timofte', dirty_metadata=False, on_demand='approved')
        Songs.objects.create(name='Har', artist=Artists.objects.create(name='Alin & Emima Timofte', dirty_metadata=True))
        Songs.objects.create(name='Pace', artist=Artists.objects.create(name='Alin Și Emima Timofte', dirty_metadata=True))
        Artists.objects.update(key='')
        song_variants.upsert()
        self.assertEqual(list(Artists.objects.all()), [editors])
        self.assertEqual(Songs.objects.filter(artist=editors).count(), 2)

    def test_a_new_spelling_of_an_artist_finds_the_artist(self):
        artist = Artists.objects.create(name='Alin si Emima Timofte')
        song = song_variants.find_or_create('Un cantec nou', 'Alin & Emima Timofte')
        self.assertEqual(song.artist, artist)

    def test_a_scraped_artist_no_song_names_any_more_is_deleted(self):
        song = Songs.objects.create(name='Har', artist=Artists.objects.create(name='Elim Band', dirty_metadata=True))
        song_variants.rename(song, 'Har', 'Corul Elim', song_variants.Sent(source='worker'))
        self.assertEqual(list(Artists.objects.values_list('name', flat=True)), ['Corul Elim'])


@override_settings(CACHES=DUMMY_CACHE)
class LostDiacriticsTests(TestCase):
    """rve-viena sends "Jeanina Iva?cu - Astazi vin ?i": its server lost every ș and ț before we got it."""

    def test_a_lost_letter_is_found_in_the_names_we_have(self):
        artist = Artists.objects.create(name='Jeanina Ivașcu')
        Songs.objects.create(name='Țara mea', artist=artist)
        make_station('rve-viena')
        report('rve-viena', 'Astazi vin ?i', artist='Jeanina Iva?cu')
        report('rve-viena', '?ara mea', artist='Jeanina Iva?cu')
        self.assertEqual(songs(), [('Jeanina Ivașcu', 'Astazi vin și'), ('Jeanina Ivașcu', 'Țara mea')])

    def test_a_name_we_do_not_have_keeps_its_question_mark_for_the_lyrics_worker(self):
        make_station('rve-viena')
        report('rve-viena', 'Cu mul?umire', artist='Naomi Mitrea')
        self.assertEqual(songs(), [('Naomi Mitrea', 'Cu mul?umire')])
