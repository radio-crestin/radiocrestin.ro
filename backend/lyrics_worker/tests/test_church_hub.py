"""church-hub's library of Resurse Creștine's songs: read from its OpenSong ZIP, found by the words sung, kept a day."""
import io
import os
import time
import zipfile

import pytest

from lyrics_worker.church_hub import ChurchHub, parse, slug

HAR = """<song>\r
  <title>Har minunat</title>\r
  <source_filename>Har minunat - 4321</source_filename>\r
  <author>Anonim</author>\r
  <presentation>V1 C V2 C</presentation>\r
  <lyrics>\r
[V1]\r
 Har, har, minunat har,\r
 Ce m-a mântuit pe mine,\r
[C]\r
 R: /: Am fost pierdut, dar m-a găsit, :/\r
.C       G\r
 Orb am fost, acum văd bine.\r
[V2]\r
 Şi azi cânt, cânt mereu\r
</lyrics>\r
</song>"""
OTHER = """<song><title>Doamne, Tu ești mare</title><source_filename>Doamne Tu esti mare - 77</source_filename>
<presentation></presentation><lyrics>[V1]
 Doamne, Tu ești mare, cerul Te slăvește
 pământul Te laudă, marea Te vestește
</lyrics></song>"""
SUNG = 'har har minunat har ce ma mantuit pe mine am fost pierdut dar ma gasit orb am fost acum vad bine'


def library(*songs) -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w') as archive:
        archive.writestr('manifest.json', '{}')
        for number, xml in enumerate(songs):
            archive.writestr(f'{number}.opensong', xml)
    return data.getvalue()


def test_a_song_reads_as_the_hymnal_sings_it_without_chords_labels_or_repeat_marks():
    song = parse(library(HAR, '<song><title>No number</title><lyrics>[V1]\n x</lyrics></song>'))[0]
    assert (song.number, song.title, song.author) == ('4321', 'Har minunat', 'Anonim')
    assert song.lyrics == ('Har, har, minunat har,\nCe m-a mântuit pe mine,\n\n'
                           'Am fost pierdut, dar m-a găsit,\nOrb am fost, acum văd bine.\n\n'
                           'Și azi cânt, cânt mereu\n\n'
                           'Am fost pierdut, dar m-a găsit,\nOrb am fost, acum văd bine.')
    assert song.url == 'https://www.resursecrestine.ro/cantece/4321/har-minunat'
    assert slug('Bine-ai venit, Fiu de Dumnezeu!') == 'bine-ai-venit-fiu-de-dumnezeu'


def test_the_words_sung_find_the_song_and_another_songs_words_find_nothing(tmp_path):
    hub = ChurchHub(tmp_path, fetch=lambda: library(HAR, OTHER))
    assert hub.find(SUNG, 0.4).number == '4321'
    assert hub.find('a fost odată un împărat într-o țară îndepărtată', 0.4) is None


def test_the_library_is_fetched_once_a_day_and_a_failed_fetch_keeps_the_copy(tmp_path):
    fetched = []

    def fetch():
        fetched.append(1)
        if len(fetched) > 1:
            raise OSError('GitHub is down')
        return library(HAR)

    ChurchHub(tmp_path, fetch=fetch).find(SUNG, 0.4)
    ChurchHub(tmp_path, fetch=fetch).find(SUNG, 0.4)          # a fresh copy: not fetched again
    assert len(fetched) == 1
    copy = tmp_path / 'resurse-crestine-opensong.zip'
    os.utime(copy, (time.time() - 2 * 86400,) * 2)
    assert ChurchHub(tmp_path, fetch=fetch).find(SUNG, 0.4).number == '4321'   # the old copy serves
    assert len(fetched) == 2


def test_no_copy_and_no_fetch_is_an_error_the_pipeline_shrugs_off(tmp_path):
    def fetch():
        raise OSError('GitHub is down')

    with pytest.raises(OSError):
        ChurchHub(tmp_path, fetch=fetch).find(SUNG, 0.4)
