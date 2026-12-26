from unittest import mock
"""One row per song: what the scrapers and the pods send is put right and found by any spelling of the song
(services/song_names.py, services/song_variants.py), duplicates are merged, and the songs made before are put
right a batch at a time."""
from django.test import TestCase, override_settings
from django.utils import timezone

from superapp.apps.radio_crestin_scraping.services.station_service import StationService
from superapp.apps.radio_crestin_scraping.utils.data_types import SongData, StationNowPlayingData
from ..models import (
    Artists, ContentCategory, RecordingStatus, Reviews, SongLyricsVersion, SongRecording, Songs, SongVariant,
    SongVariantSource, StationsNowPlayingHistory,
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

    def test_what_is_not_a_song_is_kept_flagged_and_never_processed(self):
        report('radio-pod', 'Predica Richard Wurmbrand', artist='Sa ai cele mai multe')
        report('radio-pod', 'Domnul mi-e păstor', artist='Fratii Groza')
        flagged = {song.name: (song.not_a_song, song.lyrics_not_needed) for song in Songs.objects.all()}
        # the sermon's title was sent as the artist: swapped, and still talk
        self.assertEqual(flagged, {'Sa ai cele mai multe': ('talk', True), 'Domnul mi-e păstor': ('', False)})

    def test_one_artist_written_with_a_group_word_is_one_artist_and_its_song_one_song(self):
        report('radio-pod', 'Ce mare esti', artist='Grupul Saron')
        report('radio-pod', 'Ce mare esti', artist='Saron')
        self.assertEqual(songs(), [('Grupul Saron', 'Ce mare esti')])
        self.assertEqual(Artists.objects.count(), 1)

    def test_a_title_cut_short_or_with_words_added_is_the_artists_song_under_its_whole_title(self):
        report('radio-pod', 'Cand pe nori El va ve', artist='Advent Quartet')
        report('radio-pod', 'Cand pe nori El va veni', artist='Advent Quartet')
        report('radio-pod', 'Cand pe nori El va veni (Single)', artist='Advent Quartet')
        report('radio-pod', 'Cand pe nori El va veni (Instrumental)', artist='Advent Quartet')
        self.assertEqual(songs(), [('Advent Quartet', 'Cand pe nori El va veni'),
                                   ('Advent Quartet', 'Cand pe nori El va veni (Instrumental)')])

    def test_a_clock_time_as_the_artist_is_dropped_and_the_song_in_the_title_found(self):
        report('radio-pod', 'GABI_ILEA - Dragoste_de_Tata (03:45)', artist='22:59')
        report('radio-pod', 'GABI_ILEA - Dragoste_de_Tata (03:45)', artist='23:04')
        self.assertEqual(songs(), [('Gabi Ilea', 'Dragoste de Tata')])

    def test_every_spelling_of_a_song_is_the_same_song_and_keeps_what_was_sent_and_by_whom(self):
        scrape(self.station, name='Slava pentru imparat', artist='Alin si Emima Timofte',
               raw_title='Alin si Emima Timofte - Slava pentru imparat')
        for title, artist in [('Slavă pentru Împărat', 'Alin și Emima Timofte'),
                              ('Slava pentru imparat (Official Video)', 'Alin & Emima Timofte'),
                              ('17. Slava pentru imparat', 'Emima si Alin Timofte'),
                              ('Slava pentru imparat (feat. TB Music)', 'Alin si Emima Timofte')]:
            report('radio-pod', title, artist=artist)
        # named as the spelling with diacritics writes it
        self.assertEqual(songs(), [('Alin și Emima Timofte', 'Slavă pentru Împărat')])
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

    def test_a_merged_songs_id_still_finds_the_song_it_was_merged_into(self):
        from django.urls import reverse
        from ..services.review_service import ReviewService
        duplicate_id = self.duplicate.pk
        song_variants.merge(self.duplicate, self.kept)
        self.assertEqual(song_variants.current_id(duplicate_id), self.kept.pk)
        self.assertEqual(song_variants.current_id(self.kept.pk), self.kept.pk)
        lyrics = self.client.get(reverse('api_v1_song_lyrics', args=[duplicate_id]))
        self.assertEqual((lyrics.status_code, lyrics.json()['id']), (200, self.kept.pk))
        ReviewService.upsert(station_id=self.station.pk, ip_address='1.2.3.4', stars=5, song_id=duplicate_id)
        self.assertEqual(Reviews.objects.get().song_id, self.kept.pk)

    def test_a_duplicates_plays_reviews_lyrics_recording_categories_and_spellings_go_to_the_song_kept(self):
        StationsNowPlayingHistory.objects.create(station=self.station, song=self.duplicate, timestamp='2026-12-09T10:00Z')
        Reviews.objects.create(station=self.station, song=self.duplicate, stars=5, ip_address='1.2.3.4')
        SongLyricsVersion.objects.create(song=self.duplicate, source='youtube', lyrics='Har, har')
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
                         ('Har, har', 'youtube', 'https://c/x.jpg'))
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
        gabi = Artists.objects.create(name='GABI ILEA')
        clean = Songs.objects.create(name='Dragoste de Tata', artist=gabi)
        clock = Artists.objects.create(name='22:59')
        junk = [Songs.objects.create(name='GABI_ILEA - Dragoste_de_Tata (03:45)', artist=clock),
                Songs.objects.create(name='GABI ILEA - Dragoste de Tata (03:45)', artist=Artists.objects.create(name='08:14'))]
        inside = Songs.objects.create(name='Adriana Stoica- Du te la El la cruce')
        StationsNowPlayingHistory.objects.create(station=make_station('radio-test'), song=junk[0],
                                                 timestamp='2026-12-09T10:00Z')

        self.assertEqual(song_variants.upsert(limit=2), 2)
        self.assertEqual(song_variants.upsert(), 2)
        self.assertEqual(song_variants.upsert(), 0)

        self.assertEqual(songs(), [('Adriana Stoica', 'Du te la El la cruce'), ('GABI ILEA', 'Dragoste de Tata')])
        self.assertEqual(StationsNowPlayingHistory.objects.get().song_id, clean.pk)
        inside.refresh_from_db()
        self.assertEqual(inside.name, 'Du te la El la cruce')
        self.assertEqual(song_variants.find_or_create('GABI_ILEA - Dragoste_de_Tata (03:45)', '21:00'), clean)


@override_settings(CACHES=DUMMY_CACHE)
class NearDuplicatesMadeBeforeTests(TestCase):
    def test_once_the_backlog_is_done_one_artists_titles_that_are_one_song_are_merged(self):
        quartet = Artists.objects.create(name='Advent Quartet')
        cut = Songs.objects.create(name='Cand pe nori El va ve', artist=quartet, dirty_metadata=True)
        whole = Songs.objects.create(name='Cand pe nori El va veni', artist=quartet, dirty_metadata=True)
        Songs.objects.create(name='Cantarea Anei', artist=quartet)
        Songs.objects.create(name='Cantarea Mariei', artist=quartet)
        StationsNowPlayingHistory.objects.create(station=make_station('radio-test'), song=whole,
                                                 timestamp='2026-12-09T10:00Z')
        while song_variants.upsert():
            pass
        self.assertEqual(songs(), [('Advent Quartet', 'Cand pe nori El va veni'), ('Advent Quartet', 'Cantarea Anei'),
                                   ('Advent Quartet', 'Cantarea Mariei')])
        kept = Songs.objects.get(name='Cand pe nori El va veni')
        self.assertEqual(StationsNowPlayingHistory.objects.get().song, kept)
        merged = cut.pk if kept.pk != cut.pk else whole.pk
        self.assertIn(merged, SongVariant.objects.filter(song=kept).values_list('merged_song_id', flat=True))

    def test_an_artist_written_two_ways_with_a_song_of_the_same_title_is_one_artist(self):
        one = Artists.objects.create(name='Mihaela Smalberger')
        two = Artists.objects.create(name='Mihaela Smalbergher')
        for artist, titles in ((one, ('Har minunat', 'Isus e Domn')), (two, ('Har minunat', 'Pace'))):
            for title in titles:
                Songs.objects.create(name=title, artist=artist)
        other = Artists.objects.create(name='Mihaela Smalbergera')     # alike, but no song in common: another
        Songs.objects.create(name='Lumina', artist=other)
        Songs.objects.create(name='Pace adanca', artist=other)
        while song_variants.upsert():
            pass
        self.assertEqual(sorted(Artists.objects.values_list('name', flat=True)),
                         ['Mihaela Smalberger', 'Mihaela Smalbergera'])
        self.assertEqual([title for artist, title in songs() if artist == 'Mihaela Smalberger'],
                         ['Har minunat', 'Isus e Domn', 'Pace'])

    def test_a_song_put_right_whose_artist_is_written_like_another_takes_that_artists_song(self):
        # Its artist tidied ("Alin & Emima Timofte,") is, by its key, the editors' "Alin si Emima Timofte",
        # who already has the song: one song, not a second row with the same title and artist.
        scraped = Artists.objects.create(name='Alin & Emima Timofte,', dirty_metadata=True)
        Songs.objects.create(name='Azi vin la tine', artist=scraped)
        editors = Artists.objects.create(name='Alin si Emima Timofte', dirty_metadata=False)
        Songs.objects.create(name='Azi vin la tine', artist=editors)
        while song_variants.upsert():
            pass
        self.assertEqual(songs(), [('Alin si Emima Timofte', 'Azi vin la tine')])

    def test_a_song_that_cannot_be_put_right_is_left_as_it_is_and_the_backlog_goes_on(self):
        from unittest.mock import patch
        broken = Songs.objects.create(name='Har', artist=Artists.objects.create(name='Elim'))
        Songs.objects.create(name='Pace (Official Video)', artist=Artists.objects.create(name='Betel'))
        real = song_variants._put_right

        def put_right(song):
            if song.pk == broken.pk:
                raise RuntimeError('a database error')
            real(song)

        with patch.object(song_variants, '_put_right', put_right), self.assertLogs(song_variants.logger, 'ERROR'):
            while song_variants.upsert():
                pass
        self.assertEqual(songs(), [('Betel', 'Pace'), ('Elim', 'Har')])
        self.assertTrue(SongVariant.objects.filter(key=f'#{broken.pk}').exists())

    def test_renamed_to_an_artists_only_song_it_merges_with_it_and_keeps_that_artist(self):
        # The song kept is the older; merging drops the duplicate's artist, which had only that song, for a
        # moment: the renamed song must not point at the deleted row.
        older = Songs.objects.create(name='Isus s-a nascut - David Lela')
        Songs.objects.create(name='Isus s-a nascut', artist=Artists.objects.create(name='David Lela', dirty_metadata=True))
        kept = song_variants.rename(older, 'Isus s-a nascut', 'David Lela', song_variants.Sent())
        self.assertEqual(songs(), [('David Lela', 'Isus s-a nascut')])
        self.assertTrue(Artists.objects.filter(pk=kept.artist_id).exists())

    def test_rows_made_before_that_are_not_songs_are_flagged(self):
        song = Songs.objects.create(name='Neemia 12', artist=Artists.objects.create(name='www.rvesv.ro'))
        while song_variants.upsert():
            pass
        song.refresh_from_db()
        self.assertEqual((song.not_a_song, song.lyrics_not_needed), ('bible_reading', True))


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

        # spelled with diacritics, as the user wants a name written with and without them
        self.assertEqual(list(Artists.objects.values_list('name', flat=True)),
                         ['Sunny Tranca, Cristina Chirigut și RPC Kid'])
        self.assertEqual(songs(), [('Sunny Tranca, Cristina Chirigut și RPC Kid', 'Colind'),
                                   ('Sunny Tranca, Cristina Chirigut și RPC Kid', 'E sărbătoare')])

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

    def test_an_artist_written_all_in_capitals_takes_a_names_capitals(self):
        shouted = Artists.objects.create(name='AURICA MURASAN', dirty_metadata=True)
        song = song_variants.find_or_create('Anii vietii', 'Aurica Murasan')
        self.assertEqual(song.artist, shouted)
        self.assertEqual(Artists.objects.get(pk=shouted.pk).name, 'Aurica Murasan')
        song_variants.find_or_create('Amintiri', 'AURICA MURASAN')      # a station that sends it in capitals
        self.assertEqual(list(Artists.objects.values_list('name', flat=True)), ['Aurica Murasan'])

    def test_an_editors_artist_keeps_its_capitals(self):
        editors = Artists.objects.create(name='ELIM HARMONY', dirty_metadata=False)
        song_variants.find_or_create('Har', 'Elim Harmony')
        self.assertEqual(Artists.objects.get(pk=editors.pk).name, 'ELIM HARMONY')

    def test_a_spelling_with_diacritics_names_the_song_and_its_artist(self):
        song = song_variants.find_or_create('E sarbatoare', 'Ioan Taranu')
        again = song_variants.find_or_create('E sărbătoare', 'Ioan Țăranu')
        self.assertEqual(again.pk, song.pk)
        self.assertEqual(songs(), [('Ioan Țăranu', 'E sărbătoare')])
        song_variants.find_or_create('E sarbatoare', 'Ioan Taranu')       # the spelling without stays out
        self.assertEqual(songs(), [('Ioan Țăranu', 'E sărbătoare')])

    def test_artists_merged_keep_the_name_with_diacritics(self):
        plain = Artists.objects.create(name='Ioan Taranu', dirty_metadata=True)
        Songs.objects.create(name='Har', artist=plain)
        Songs.objects.create(name='Pace', artist=plain)
        written = Artists.objects.create(name='Ioan Țăranu', dirty_metadata=True)
        Songs.objects.create(name='Colind', artist=written)
        song_variants.merge_artists(written, plain)
        self.assertEqual(list(Artists.objects.values_list('name', flat=True)), ['Ioan Țăranu'])

    def test_a_song_sent_under_an_artists_alias_is_that_artists(self):
        kept = Artists.objects.create(name='Beniamin Buble')
        Songs.objects.create(name='Har minunat', artist=kept)
        alias = Artists.objects.create(name='Beni Buble', dirty_metadata=True)
        Songs.objects.create(name='Pace', artist=alias)
        with mock.patch.object(song_variants, '_aliases', return_value={'beni buble': 'Beniamin Buble'}):
            Artists.objects.filter(pk=alias.pk).update(key='')     # as after a new alias: keyed again, merged
            song_variants.upsert_artists()
            self.assertEqual(song_variants.find_or_create('Un cantec nou', 'Beni Buble').artist, kept)
        self.assertEqual(sorted(Songs.objects.values_list('name', 'artist__name')),
                         [('Har minunat', 'Beniamin Buble'), ('Pace', 'Beniamin Buble'), ('Un cantec nou', 'Beniamin Buble')])

    def test_a_music_databases_number_after_a_name_is_the_same_artist(self):
        self.assertEqual(song_variants.artist_key('David Lela (2)'), song_variants.artist_key('David Lela'))

    def test_a_stations_hyphens_name_the_song(self):
        song = song_variants.find_or_create('S a nascut Isus', 'Grupul Betel')
        Songs.objects.filter(pk=song.pk).update(name='S a nascut Isus')      # as named before the rule
        song_variants.find_or_create('S-a nascut Isus', 'Grupul Betel')
        self.assertEqual(Songs.objects.get(pk=song.pk).name, 'S-a nascut Isus')

    def test_an_artist_named_in_small_letters_first_gets_a_capital(self):
        artist = Artists.objects.create(name='rromii din Bacesti', dirty_metadata=True)
        self.assertEqual(song_variants._named_right(artist).name, 'Rromii din Bacesti')
        self.assertEqual(song_variants.find_or_create('Sarbatorile au sosit', 'rromii din Bacesti').artist, artist)

    def test_an_artist_sent_without_some_letters_is_the_one_with_them(self):
        artist = Artists.objects.create(name='Cristian Văduva și Cristiana')
        self.assertEqual(song_variants.find_or_create('Cine canta', 'Cristian Vduva i Cristiana').artist, artist)
        Artists.objects.create(name='Ana Pop')
        self.assertEqual(song_variants.find_or_create('Cine canta', 'Ana Pop').artist.name, 'Ana Pop')

    @override_settings(CACHES=DUMMY_CACHE)
    def test_an_artist_the_old_catalogue_knew_is_known_from_its_first_song(self):
        self.assertTrue(song_variants.known_artist('Riana Hodorog'))
        self.assertTrue(song_variants.known_artist('RIANA HODOROG'))
        self.assertFalse(song_variants.known_artist('Lumina s-o purtam'))
        song = song_variants.find_or_create('Riana Hodorog', 'Lumina s-o purtam')     # rve-zalau sent it reversed
        self.assertEqual((song.name, song.artist.name), ('Lumina s-o purtam', 'Riana Hodorog'))

    @override_settings(CACHES=DUMMY_CACHE)
    def test_a_lead_artists_song_credited_with_others_is_the_leads(self):
        lead = Artists.objects.create(name='Adi Hentea', dirty_metadata=True)
        kept = Songs.objects.create(name='O, vino azi Emanuel', artist=lead)
        credited = Artists.objects.create(name='Adi Hentea, Patrick Stepan & Friends', dirty_metadata=True)
        Songs.objects.create(name='O vino azi, Emanuel', artist=credited)
        duo = Artists.objects.create(name='Catalin si Ramona Lup', dirty_metadata=True)
        Songs.objects.create(name='Imparatul nostru', artist=duo)
        Songs.objects.create(name='Imparatul nostru', artist=Artists.objects.create(name='Ramona Lup', dirty_metadata=True))
        self.assertEqual(song_variants.merge_lead_artists(), 1)
        self.assertEqual(Songs.objects.filter(name__icontains='vino azi').get(), kept)
        self.assertFalse(Artists.objects.filter(pk=credited.pk).exists())
        self.assertEqual(Songs.objects.filter(name='Imparatul nostru').count(), 2)      # Ramona leads no duo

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
        report('rve-viena', 'Marire?ie', artist='Estera Zdrem?an')
        self.assertEqual(songs(), [('Estera Zdrem?an', 'Marire?ie')])

    def test_a_letter_that_makes_a_word_is_put_back_and_finds_the_song(self):
        make_station('rve-viena')
        report('rve-viena', 'Cu mulțumire', artist='Naomi Mitrea')
        report('rve-viena', 'Cu mul?umire', artist='Naomi Mitrea')
        report('rve-viena', 'Pentru ?ara', artist='Naomi Mitrea')
        self.assertEqual(songs(), [('Naomi Mitrea', 'Cu mulțumire'), ('Naomi Mitrea', 'Pentru țara')])

    def test_a_name_is_found_with_the_marks_its_station_left_out(self):
        Artists.objects.create(name='Mădălina Doroșcan')
        make_station('rve-viena')
        report('rve-viena', 'Har', artist='Madalina Doro?can')
        self.assertEqual(songs(), [('Mădălina Doroșcan', 'Har')])

    def test_a_name_two_artists_fit_keeps_its_question_mark(self):
        for name in ('Ana Pița', 'Ana Pișa'):
            Artists.objects.create(name=name)
        make_station('rve-viena')
        report('rve-viena', 'Har', artist='Ana Pi?a')
        self.assertEqual(songs(), [('Ana Pi?a', 'Har')])


@override_settings(CACHES=DUMMY_CACHE)
class LostLettersRestoredTests(TestCase):
    """Songs made before a lost letter could be told are named again once a day (song_variants.restore_lost_letters)."""

    def setUp(self):
        self.station = make_station('rve-viena')

    def song(self, name, artist, raw_name=None, raw_artist=None):
        artist = Artists.objects.get_or_create(name=artist, defaults={'dirty_metadata': True})[0]
        song = Songs.objects.create(name=name, artist=artist)
        if raw_name:
            SongVariant.objects.create(key=song_variants.key_of(name, artist.name), song=song, name=name,
                                       artist_name=artist.name, raw_name=raw_name, raw_artist=raw_artist, station=self.station,
                                       source=SongVariantSource.POD)
        return song

    def test_a_garbled_title_is_named_right_by_the_five_minute_task(self):
        song = self.song('VestiČ?i azi pretutindeni', 'Emma Repede', 'VestiČ?i azi pretutindeni', 'Emma Repede')
        song_variants.upsert()
        song.refresh_from_db()
        self.assertEqual((song.name, song.artist.name), ('Vestiți azi pretutindeni', 'Emma Repede'))
        report('rve-viena', 'VestiČ?i azi pretutindeni', artist='Emma Repede')
        self.assertEqual(Songs.objects.count(), 1)

    def test_a_swapped_title_and_artist_join_the_song_the_right_way_round(self):
        right = self.song('Nu va temeti', 'Anelise Copil', 'Nu va temeti', 'Anelise Copil')
        swapped = self.song('Anelise Copil', 'Nu va teme?i', 'Anelise Copil', 'Nu va teme?i')
        StationsNowPlayingHistory.objects.create(station=self.station, song=swapped, timestamp=timezone.now())
        self.assertEqual(song_variants.restore_lost_letters(), 1)
        self.assertEqual(songs(), [('Anelise Copil', 'Nu va temeți')])
        self.assertEqual(StationsNowPlayingHistory.objects.get().song_id, right.pk)
        self.assertEqual(song_variants.current_id(swapped.pk), right.pk)
        self.assertEqual(list(Artists.objects.values_list('name', flat=True)), ['Anelise Copil'])
        report('rve-viena', 'Anelise Copil', artist='Nu va teme?i')
        self.assertEqual(Songs.objects.count(), 1)

    def test_a_space_lost_with_the_letter_comes_back_from_what_was_sent(self):
        self.song('Spre?ara mea frumoasa', 'Sorin Piu', 'Spre ?ara mea frumoasa', 'Sorin Piu')
        song_variants.restore_lost_letters()
        self.assertEqual(songs(), [('Sorin Piu', 'Spre țara mea frumoasa')])

    def test_a_song_without_what_was_sent_is_named_from_its_name(self):
        self.song('Lumină pe cărarea vie?ii', 'Emma Repede')
        song_variants.restore_lost_letters()
        self.assertEqual(songs(), [('Emma Repede', 'Lumină pe cărarea vieții')])

    def test_what_is_not_certain_stays(self):
        self.song('Rain Down', 'Delirious?', 'Rain Down', 'Delirious?')
        self.song('You Won?t Let Go', 'Michael W. Smith', 'You Won?t Let Go', 'Michael W. Smith')
        self.song('Vino acasa?', 'Elim', 'Vino acasa ?', 'Elim')
        before = songs()
        self.assertEqual(song_variants.restore_lost_letters(), 0)
        self.assertEqual(songs(), before)


@override_settings(CACHES=DUMMY_CACHE)
class SwappedTests(TestCase):
    def setUp(self):
        make_station('radio-pod')

    def test_an_artist_sent_as_the_title_is_swapped_back(self):
        report('radio-pod', 'Har', artist='Anelise Copil')
        report('radio-pod', 'Anelise Copil', artist='Craciunul a sosit')
        self.assertEqual(songs(), [('Anelise Copil', 'Craciunul a sosit'), ('Anelise Copil', 'Har')])

    def test_a_title_that_reads_as_a_name_stays_the_title(self):
        report('radio-pod', 'Har', artist='Maria Magdalena')
        report('radio-pod', 'Maria Magdalena', artist='Corul de copii Elim')       # a group's name
        report('radio-pod', 'Tatal Nostru', artist='Ceata noua')         # no artist's name
        report('radio-pod', 'Domnul Isus', artist='Ce bine e')
        self.assertEqual({title for _, title in songs()}, {'Har', 'Maria Magdalena', 'Tatal Nostru', 'Domnul Isus'})


@override_settings(CACHES=DUMMY_CACHE)
class LeftOutLettersTests(TestCase):
    """rve-hunedoara sends "Diana Pup - Vin Srbtorile De Crciun": its software leaves out every ă, ș and ț."""

    def setUp(self):
        self.station = make_station('rve-hunedoara')

    def test_a_word_that_is_no_word_without_them_gets_them_back(self):
        scrape(self.station, name='Vin Srbtorile De Crciun', artist='Diana Pup')
        self.assertEqual(songs(), [('Diana Pup', 'Vin Sărbătorile De Crăciun')])

    def test_a_title_of_words_takes_them_from_another_artists_song(self):
        Songs.objects.create(name='O noapte sfântă', artist=Artists.objects.create(name='Corul Betel'))
        scrape(self.station, name='O noapte sfânt', artist='Poarta Cerului')
        scrape(self.station, name='Cântm slav lui Dumnezeu', artist='Poarta Cerului')
        self.assertEqual(songs(), [('Corul Betel', 'O noapte sfântă'), ('Poarta Cerului', 'Cântăm slav lui Dumnezeu'),
                                   ('Poarta Cerului', 'O noapte sfântă')])

    def test_a_short_title_or_one_sent_with_the_letters_keeps_its_words(self):
        Songs.objects.create(name='Colindă', artist=Artists.objects.create(name='Adi Gliga'))
        Songs.objects.create(name='Tu ești sfântă mireasă', artist=Artists.objects.create(name='Corul Elim'))
        scrape(self.station, name='Colind', artist='Simina')
        scrape(self.station, name='Tu ești sfânt mireasă', artist='Simina')
        self.assertIn(('Simina', 'Colind'), songs())
        self.assertIn(('Simina', 'Tu ești sfânt mireasă'), songs())

    def test_a_song_named_without_them_is_renamed_and_merged(self):
        artist = Artists.objects.create(name='Diana Pup', dirty_metadata=True)
        damaged = Songs.objects.create(name='Vin Srbtorile De Crciun', artist=artist)
        SongVariant.objects.create(key=f'#{damaged.pk}', song=damaged, name=damaged.name, artist_name='Diana Pup',
                                   raw_name='Vin Srbtorile De Crciun', raw_artist='Diana Pup', station=self.station,
                                   source=SongVariantSource.SCRAPER)
        Songs.objects.create(name='Vin Sărbătorile De Crăciun', artist=artist)
        song_variants.name_again(Songs.objects.filter(pk=damaged.pk))
        self.assertEqual(songs(), [('Diana Pup', 'Vin Sărbătorile De Crăciun')])
        scrape(self.station, name='Vin Srbtorile De Crciun', artist='Diana Pup')
        self.assertEqual(songs(), [('Diana Pup', 'Vin Sărbătorile De Crăciun')])


@override_settings(CACHES=DUMMY_CACHE)
class ProgrammesTests(TestCase):
    def test_a_programmes_airings_are_one_song_and_its_name_no_artist(self):
        station = make_station('radio-test')
        scrape(station, name='Cuvantul lui Dumnezeu pentru astazi Ep.343 - 09 decembrie 2026',
               artist='3.MIERCURI Cuvantul AZI 09 decembrie')
        scrape(station, name='Cuvantul lui Dumnezeu pentru astazi Ep.344 - 10 decembrie 2026',
               artist='4.JOI Cuvantul AZI 10 decembrie')
        self.assertEqual(list(Songs.objects.values_list('name', 'artist', 'not_a_song')),
                         [('Cuvantul lui Dumnezeu pentru astazi', None, 'programme')])
        self.assertEqual(Artists.objects.count(), 0)

    def test_a_placeholder_title_makes_no_song(self):
        scrape(make_station('radio-test'), name='Track 03', artist='The Messengers')
        self.assertEqual((Songs.objects.count(), Artists.objects.count()), (0, 0))


@override_settings(CACHES=DUMMY_CACHE)
class NamedAgainTests(TestCase):
    """Songs named by older rules take today's names from what was first sent (song_variants.name_again)."""

    def setUp(self):
        self.station = make_station('radio-test')

    def made_by_older_rules(self, name, artist, raw_name, raw_artist):
        song = Songs.objects.create(name=name, artist=Artists.objects.create(name=artist, dirty_metadata=True) if artist else None)
        SongVariant.objects.create(key=f'#{song.pk}', song=song, name=name, artist_name=artist or '',
                                   raw_name=raw_name, raw_artist=raw_artist, station=self.station,
                                   source=SongVariantSource.POD)
        return song

    def test_a_programme_takes_its_name_and_is_flagged(self):
        self.made_by_older_rules('Decembrie 2026', None,
                                 'Cuvantul lui Dumnezeu pentru astazi Ep.343 - 09 decembrie 2026',
                                 '3.MIERCURI Cuvantul AZI 09 decembrie')
        self.assertEqual(song_variants.name_again(Songs.objects.all()), {'flagged': 1, 'renamed': 1})
        self.assertEqual(list(Songs.objects.values_list('name', 'artist', 'not_a_song')),
                         [('Cuvantul lui Dumnezeu pentru astazi', None, 'programme')])

    def test_an_artist_written_in_capitals_takes_a_names_capitals(self):
        self.made_by_older_rules('Amintiri', 'AURICA MURASAN', 'Amintiri', 'AURICA MURASAN')
        self.assertEqual(song_variants.name_again(Songs.objects.all()), {'artist written better': 1})
        self.assertEqual(list(Artists.objects.values_list('name', flat=True)), ['Aurica Murasan'])

    def test_an_artist_a_clean_station_wrote_in_capitals_takes_a_names_capitals(self):
        song = self.made_by_older_rules('Fara Tine', 'SARON GRUP', 'Fara Tine', 'SARON GRUP')
        Artists.objects.filter(pk=song.artist_id).update(dirty_metadata=False)     # a station with clean metadata
        self.assertEqual(song_variants.name_again(Songs.objects.all()), {'artist written better': 1})
        self.assertEqual(list(Artists.objects.values_list('name', flat=True)), ['Saron Grup'])

    def test_a_pictures_file_name_is_no_picture(self):
        song = self.made_by_older_rules('Gandurile Tale', 'Sunny Tranca', 'Gandurile Tale', 'Sunny Tranca')
        Songs.objects.filter(pk=song.pk).update(thumbnail_url='Sunny Tranca - Gandurile Tale (cu intro).jpg')
        self.assertEqual(song_variants.name_again(Songs.objects.all()), {'broken picture dropped': 1})
        self.assertEqual(Songs.objects.get(pk=song.pk).thumbnail_url, '')

    def test_a_placeholder_is_deleted_its_review_keeps_its_name(self):
        song = self.made_by_older_rules('Track 03', 'The Messengers', 'Track 03', 'The Messengers')
        Reviews.objects.create(station=self.station, song=song, ip_address='10.0.0.1', stars=5)
        StationsNowPlayingHistory.objects.create(station=self.station, song=song, timestamp=timezone.now())
        self.assertEqual(song_variants.name_again(Songs.objects.all()), {'deleted': 1})
        self.assertEqual((Songs.objects.count(), Artists.objects.count()), (0, 0))
        self.assertEqual(list(Reviews.objects.values_list('song', 'song_title', 'song_artist')),
                         [(None, 'Track 03', 'The Messengers')])
        self.assertIsNone(StationsNowPlayingHistory.objects.get().song)

    def test_two_songs_that_are_one_now_are_merged(self):
        self.made_by_older_rules('Pentru cine Ai venit? (cu Roxana Rus)', 'Andreea Damian',
                                 'Pentru cine Ai venit? (cu Roxana Rus)', 'Andreea Damian')
        scrape(self.station, name='Pentru cine Ai venit?', artist='Andreea Damian')
        song_variants.name_again(Songs.objects.all())
        self.assertEqual(songs(), [('Andreea Damian', 'Pentru cine Ai venit?')])

    def test_a_song_named_right_is_left_alone(self):
        scrape(self.station, name='Har peste har', artist='Elim')
        self.assertEqual(song_variants.name_again(Songs.objects.all()), {})
