"""The rules that put a station's song title and artist right (superapp/apps/radio_crestin/services/song_names.py),
checked on rows the songs table held in December 2026. The module needs only the standard library, so it is
loaded by its path: CI runs these without Django.

    python3 -m pytest backend/api/tests/test_song_names.py
"""
import importlib.util
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[1] / 'superapp' / 'apps' / 'radio_crestin' / 'services' / 'song_names.py'
spec = importlib.util.spec_from_file_location('song_names', PATH)
song_names = importlib.util.module_from_spec(spec)
spec.loader.exec_module(song_names)

KNOWN_ARTISTS = {'Ruben Birle', 'Betel Worship Cluj', 'Irina Radis', 'Alin Timofte', 'Speranta', 'Alin si Emima Timofte', '1907'}


def tidy(title, artist):
    return song_names.tidy(title, artist, is_artist=KNOWN_ARTISTS.__contains__)


@pytest.mark.parametrize('title, artist, expected', [
    # A clock time as the artist, the song in the title.
    ('GABI_ILUT - Dragoste_de_Tata (03:45)', '22:59', ('Dragoste de Tata', 'Gabi Ilut')),
    ('Otto Pascal - 11 - Hai sa ne unim (04:18)', '12:25', ('Hai sa ne unim', 'Otto Pascal')),
    ('Unknown Artist - Vasul de alabastru Revive (03:47)', '08:14', ('Vasul de alabastru Revive', None)),
    ('Sfant din vesnicie - Alin si Emima Timofte | Official Video (04:58)', '07:42',
     ('Sfant din vesnicie', 'Alin si Emima Timofte')),
    ('090926 - 1400 (00:41)', '14:41', (None, None)),
    ('DOR DE IZVOR - 27.09.2026 (29:43)', '07:29', ('Dor de izvor', None)),    # the date dropped, then sentence case
    ('2024 - Promo RadioSOS (00:29)', '21:27', ('Promo RadioSOS', None)),
    ('Logic Pro X', '16:08', ('Logic Pro X', None)),
    ('I Depend On You', 'Various Artists', ('I Depend On You', None)),
    # The artist inside the title, after any dash or bar.
    ('Adriana Stoica- Du te la El la cruce', None, ('Du te la El la cruce', 'Adriana Stoica')),
    ('Coca Saroni-Ești pregătit să zbori', None, ('Ești pregătit să zbori', 'Coca Saroni')),
    ('Manu Negrea | Ne-om vedea la rapire', '', ('Ne-om vedea la rapire', 'Manu Negrea')),
    ('Onisim Grab | Sus strajere ! NOU 2024', None, ('Sus strajere!', 'Onisim Grab')),
    # Romanian hyphens are not separators.
    ('Cand Isus Cristos m-a mantuit', None, ('Cand Isus Cristos m-a mantuit', None)),
    ('Isus-Hristos e Domnul', None, ('Isus-Hristos e Domnul', None)),
    ('Ne-om vedea la rapire', 'Manu Negrea', ('Ne-om vedea la rapire', 'Manu Negrea')),
    # Track numbers, but not numbers that are the title or the artist.
    ('17. As fi dorit sa vad eu steaua', 'Emima Stan', ('As fi dorit sa vad eu steaua', 'Emima Stan')),
    ('03 In neagra noapte', 'Mariana Somesan', ('In neagra noapte', 'Mariana Somesan')),
    ('@ Veniti sa ne-nchinam Lui', 'Messis', ('Veniti sa ne-nchinam Lui', 'Messis')),
    ('10.000 motive', 'Alin Timofte', ('10.000 motive', 'Alin Timofte')),
    ('12 Apostoli', 'Grup Alfa', ('12 Apostoli', 'Grup Alfa')),
    ('Intr-o iesle', '1907', ('Intr-o iesle', '1907')),
    ('Asculta, suflete (Acoustic Session)', '477', ('Asculta, suflete (Acoustic Session)', '477')),
    ('O ce splendoare', '07', ('O ce splendoare', None)),
    ('Sa te vedem asa cum esti', '12.00 003', ('Sa te vedem asa cum esti', None)),
    # The album in the artist.
    ('Intr - un sat ne\'nsemnat din Iudeea', 'Speranta pentru copii Vol.7',
     ('Intr-un sat ne\'nsemnat din Iudeea', 'Speranta pentru copii')),
    ('Stau in prezenta Ta', 'Doris & Eunice vol.01', ('Stau in prezenta Ta', 'Doris & Eunice')),
    ('7.Dorin Cazacu- E o zi', 'CD4', ('E o zi', 'Dorin Cazacu')),
    # Title and artist swapped: album marks in the title, or a known artist as the title.
    ('Cornelia, Mirela și Tabita URSULESCU- nr.3, vol.8, 2022.', 'AȘA E DRUMUL POCĂINȚEI',
     ('Așa e drumul pocăinței', 'Cornelia, Mirela și Tabita URSULESCU')),
    ('Betel Worship Cluj', 'Tu esti bun', ('Tu esti bun', 'Betel Worship Cluj')),
    ('Speranta', 'Alin Timofte', ('Speranta', 'Alin Timofte')),
    # A known artist starting a title that has none.
    ('Irina Radis Aleluia e cantarea mea', None, ('Aleluia e cantarea mea', 'Irina Radis')),
    ('Ruben Birle 13.Ultimul cuvant', None, ('Ultimul cuvant', 'Ruben Birle')),
    ('Adi Kovaci - & Dodo Danciu - Puterea Crucii Lui Live', None,
     ('Puterea Crucii Lui Live', 'Adi Kovaci & Dodo Danciu')),
    # The artist repeated in the title.
    ('Puiu Chibici & Grupul Mesia - Israel', 'Puiu Chibici & Grupul Mesia', ('Israel', 'Puiu Chibici & Grupul Mesia')),
    ('Teo Family - Ma Iubesti (Official Video)', 'Teo Family', ('Ma Iubesti', 'Teo Family')),
    # Spacing around punctuation, in the artist and the title.
    ('E sărbătoare', 'Sunny Tranca ,Cristina Chirigut și RPC Kid', ('E sărbătoare', 'Sunny Tranca, Cristina Chirigut și RPC Kid')),
    ('Impreuna', 'Razvan Reste,Dodo Danciu&Sarah Handaric', ('Impreuna', 'Razvan Reste, Dodo Danciu & Sarah Handaric')),
    ('Ancora', '10,000 Fathers, Jon Jones', ('Ancora', '10,000 Fathers, Jon Jones')),
    ('Doamne ,Tu esti bun ( live )', 'Elim', ('Doamne, Tu esti bun (live)', 'Elim')),
    # "și" sent as "?i" by a server without ș.
    ('Astazi vin ?i', 'Jeanina Iva?cu', ('Astazi vin și', 'Jeanina Iva?cu')),
    ('?i totu?i', 'Grup', ('Și totuși', 'Grup')),
    ('Cine e ?', 'Grup', ('Cine e?', 'Grup')),
    # Text a server encoded wrong (songs played in the week to December 9, 2026).
    ('PersonalitÄ?È?i remarcabile', 'Radio', ('Personalități remarcabile', None)),   # "Radio" is no artist
    ('GÃ¢ndiÈ\x9bi-vÄ\x83 la lucrurile de sus', 'RVE', ('Gândiți-vă la lucrurile de sus', 'RVE')),
    ("Childrenâ€™s Song of the Nativity", 'Alexandra Kidgell', ('Children’s Song of the Nativity', 'Alexandra Kidgell')),
    ('Taina inimii \x96 Naomi si George Vartej', None, ('Naomi si George Vartej', 'Taina inimii')),
    ('O ce veste minunată\x83', 'Corul de copii Celest', ('O ce veste minunată', 'Corul de copii Celest')),
    ('Canta\ufffdi toti de bucurie', 'Corul Betania', ('Cantați toti de bucurie', 'Corul Betania')),
    ('God\ufffds Gift To Us', 'Natalie Grant', ('God’s Gift To Us', 'Natalie Grant')),
    ('Joy To the World', 'FBCP Worship \ufffd Joy To the World', ('Joy To the World', 'FBCP Worship')),
    ('te laudam', 'Lucian &amp;Adelina', ('Te laudam', 'Lucian & Adelina')),
    ('EU STRIG LAUDAT SA FIE DOMNUL', 'Luana Ady', ('Eu strig laudat sa fie Domnul', 'Luana Ady')),
    ('fr.alba - glorii din cer', 'fr.alba', ('Glorii din cer', 'Fr.alba')),
    ('Veniţi cu credinţă', 'Dan Dumitrana', ('Veniți cu credință', 'Dan Dumitrana')),
    ('Noapte Sfântã', 'Adi Gliga', ('Noapte Sfântă', 'Adi Gliga')),
    ('05 - Nicidecum Eu Nu Am Sa Te Las(www.iertare.ro)', 'Biji Din Barbulesti',
     ('Nicidecum Eu Nu Am Sa Te Las', 'Biji Din Barbulesti')),
    ('(www.resursecrestine.ro)', '05 Fericit voi fi', ('Fericit voi fi', None)),
    ('VENITI SA NE INCHINAM', 'IONUT & ADELA CRACIUN', ('Veniti sa ne inchinam', 'Ionut & Adela Craciun')),
    ('Adore', 'BBSO', ('Adore', 'BBSO')),
    ('LAUDA', 'TREI DOI UNU & CONTRAST', ('LAUDA', 'Trei Doi Unu & Contrast')),
    # Right already.
    ('Slava pentru imparat', 'Alin si Emima Timofte', ('Slava pentru imparat', 'Alin si Emima Timofte')),
    ('Pruncul Împărat', 'Amalia Decean', ('Pruncul Împărat', 'Amalia Decean')),
])
def test_a_stations_title_and_artist_are_put_right(title, artist, expected):
    assert tidy(title, artist) == expected


@pytest.mark.parametrize('sent, title', [
    # Sent by stations, December 2026: the "?" is the one letter that makes a Romanian word.
    ('VestiČ?i azi pretutindeni', 'Vestiți azi pretutindeni'),
    ('Nu va teme?i', 'Nu va temeți'),
    ('CĂ˘Č?tigaČ?i prin Iubire', 'Câștigați prin Iubire'),
    ('Cu bucurie să cĂ˘ntaČ?i', 'Cu bucurie să cântați'),
    ('Ă?ngeri mii', 'Îngeri mii'),
    ('O, Betleem, oraČ? micuČ?', 'O, Betleem, oraș micuț'),        # a letter's bytes, at a word's end too
    ('?ngeri mii în ceruri cântă', 'Îngeri mii în ceruri cântă'),
    ('?tiin?a și Biblia', 'Știința și Biblia'),
    ('Cauta?i Împara?ia!', 'Cautați Împarația!'),                  # only the lost letters change
    ('A?a cum e?ti Isus te cheama azi', 'Așa cum ești Isus te cheama azi'),
    ('Dobînde?te în?elepciunea', 'Dobîndește înțelepciunea'),
    ('Cin’ se roaga pentru ?ara', 'Cin’ se roaga pentru țara'),    # its space stays
    ('LAUDA?I PE DOMNUL', 'Laudați pe Domnul'),
    # More than one letter makes a word: "îți" and "își", "și-am" and "ți-am", "rău" and "râu".
    ('Cine î?i aminte?te de Tine?', 'Cine î?i amintește de Tine?'),
    ('?i-am cântat', '?i-am cântat'),
    ('Un r?u de har', 'Un r?u de har'),
    # No word we know, another language, a question.
    ('Marire?ie', 'Marire?ie'),
    ("I?ll Be Home for Christmas", "I?ll Be Home for Christmas"),
    ('You Won?t Let Go', 'You Won?t Let Go'),
    ('Ce mai astepti ? Vino acasa', 'Ce mai astepti? Vino acasa'),
    ('Cine e?', 'Cine e?'),
    ('VII ACASĂ?', 'VII ACASĂ?'),
])
def test_a_lost_letter_comes_back_where_only_one_makes_a_word(sent, title):
    assert tidy(sent, 'Diana Pup') == (title, 'Diana Pup')


@pytest.mark.parametrize('sent, artist', [
    ('Cătălin Č?i Ramona Lup', 'Cătălin și Ramona Lup'),
    ('Speran?a și Prietenii', 'Speranța și Prietenii'),
    ('Ana Pi?a', 'Ana Pi?a'),               # a short word in a name may be anyone's
    ('Magda E?cu', 'Magda E?cu'),
    ('Delirious?', 'Delirious?'),
    ('Andrei ?ibrea', 'Andrei ?ibrea'),
])
def test_a_names_lost_letter_comes_back_in_a_long_word(sent, artist):
    assert tidy('Har', sent) == ('Har', artist)


def test_a_title_sent_as_the_artist_and_a_name_as_the_title_are_swapped():
    # A title's words as the artist and only a name as the title: sent the other way around (user, 2026-12-09).
    assert song_names.tidy('Betel Worship Cluj', 'Tu esti bun') == ('Tu esti bun', 'Betel Worship Cluj')
    # "artist - title" is assumed, as most titles with a separator are.
    assert song_names.tidy('Ce frumos - Grup Nou (03:10)', '07:42') == ('Grup Nou', 'Ce frumos')


SINGERS = {'Fratii Groza', 'Shane & Shane'}.__contains__


@pytest.mark.parametrize('title, artist, expected', [
    # Programmes and daily devotionals: dated, or a programme's time slot.
    ('2026.07.19 - VERSETUL ZILEI duminica (00:46)', '06:51', 'programme'),
    ('Cuvantul Lui Dumnezeu pentru Astazi - 02.12.2025', 'Cuvantul Lui Dumnezeu pentru astazi', 'programme'),
    ('Cu bratele deschise - Ep.338 - Idei gresite', '16 Octombrie', 'programme'),
    # Bible readings, but a psalm a known artist sings is a song.
    ('Neemia 12', 'www.rvesv.ro', 'bible_reading'),
    ('FCBH Acts VPK', 'Faith Comes By Hearing', 'bible_reading'),
    ('Psalmul 103', 'Fratii Groza', ''),
    ('Psalm 84', 'Shane & Shane', ''),
    # Sermons, talks, news, ads, spots, jingles, station ids.
    ('Ep.121 - Crucea este proba dragostei', 'Armonia promisiunii', 'talk'),
    ('Predica Richard Wurmbrand', 'Sa ai cele mai multe', 'talk'),
    ('Stiri Radio Romania Actualitati', 'Coroban Andreea', 'talk'),
    ('Reclama Pensiunea Casa Boca', '', 'talk'),
    ('JINGLE FILADELFIA 2015 03', 'RADIO FILADELFIA', 'talk'),
    ('Iosif (Partea 4)', 'Povestiri si lectii', 'talk'),
    # Songs, though their words are in talks too.
    ('Domnul mi-e păstor', 'Fratii Groza', ''),
    ('Rugaciune Pentru Cetate', 'Alin si Emima Timofte', ''),
    ('Tata, vorbeste sunt aici', 'Sunny', ''),
    ('Just A Little Talk With Jesus', 'Amy Grant', ''),
    ('Good News', 'Avalon', ''),
    ('Jingle Bells', 'Christmas songs', ''),
    ('GABI_ILUT - Dragoste_de_Tata (03:45)', '22:59', ''),
])
def test_what_is_not_a_song(title, artist, expected):
    assert song_names.not_a_song(title, artist, is_artist=SINGERS) == expected


@pytest.mark.parametrize('a, b, kept', [
    ('Seara cand apare luna', 'Seara cind apare luna', 'Seara cand apare luna'),          # a typo
    ('Viziune penru viata', 'Viziune pentru viață', 'Viziune pentru viață'),               # the better spelled
    ('Cand pe nori El va ve', 'Cand pe nori El va veni', 'Cand pe nori El va veni'),       # cut mid-word
    ('In tine ma', 'In tine ma incred', 'In tine ma incred'),                              # cut short
    ('El s-a nascut la miezul noptii', 'El s-a nascut la miezul noptii (Single)', 'El s-a nascut la miezul noptii'),
    ('Cantec de drum', 'Cantec de drum (cu text)', 'Cantec de drum'),
    # Not one song.
    ('Cantarea Anei', 'Cantarea Mariei', None),
    ('Psalmul 23', 'Psalmul 24', None),
    ('Har minunat', 'Har minunat (Instrumental)', None),
    ('Scump Isus cu intro', 'Scump Isus cu intro as vrea sa fiu ca un inger', None),
    ('Isus e Domn', 'Isus e Bun', None),
])
def test_two_titles_of_one_artist_that_are_one_song(a, b, kept):
    assert song_names.one_song(a, b) == kept
    assert song_names.one_song(b, a) == kept


@pytest.mark.parametrize('title, artist, expected', [
    # Not an artist's name: the song keeps its title, without an artist.
    ('SUPRAVIEȚUIND CU ADOLESCENȚII cu IOANA TODORAN', '#102 PODCAST', ('SUPRAVIEȚUIND CU ADOLESCENȚII cu IOANA TODORAN', None)),
    ('Ep 0168', '1.LUNI SARBA ITINERAR 168', ('Ep 0168', None)),
    ('SAMANTA BUNA', '10 IULIE', ('SAMANTA BUNA', None)),
    ('Psalm 058', 'www.rvesv.ro', ('Psalm 058', None)),
    ('Osea', 'Itinerar Biblic Ep.0856', ('Osea', None)),
    ('Te laud', 'Psalmul', ('Te laud', None)),
    ('Sustine lucrarea', 'RADIO FILADELFIA', ('Sustine lucrarea', None)),
    ('Spre Tine', 'Unknown Artist', ('Spre Tine', None)),
    ('La Ierusalim', 'Fm', ('La Ierusalim', None)),
    # An artist's name under a track number, an album mark or with a hashtag'd title: the artist kept.
    ('IOSUA | #muzicacrestina', '(29) Biji din Barbulesti', ('IOSUA', 'Biji din Barbulesti')),
    ('El te ține', 'Grupul Continental vol.5', ('El te ține', 'Grupul Continental')),
    ('Du te la El la cruce', '7.Dorin Cazacu', ('Du te la El la cruce', 'Dorin Cazacu')),
    # A person named like a book of the Bible, and band names with a number, stay artists.
    ('Har', 'Daniel', ('Har', 'Daniel')),
    ('Stanca', '4Him', ('Stanca', '4Him')),
    # A title split at its hyphen ("Mi" | "e dor"): one title again.
    ('e dor de Tine', 'Mi', ('Mi-e dor de Tine', None)),
    ('ncred in Tine', 'Mă', ('Mă-ncred in Tine', None)),
    ('a nascut Mantuitorul', 'S', ('S-a nascut Mantuitorul', None)),
])
def test_names_that_are_not_an_artists(title, artist, expected):
    assert tidy(title, artist) == expected


@pytest.mark.parametrize('name', ['Alin si Emima Timofte', 'Fratii Groza', 'Teo Family', 'Daniel', 'Samuel',
                                  'Corul Madrigal', 'Hillsong Worship', '4Him', 'Betel Worship Cluj'])
def test_artists_names_are_not_taken_for_anything_else(name):
    assert not song_names.not_an_artist(name)


@pytest.mark.parametrize('title, artist, expected', [
    # A placeholder title makes no song.
    ('Track 03', 'The Messengers', (None, None)),
    ('Unknown Artist - 09 noiembrie (03:42)', '16:46', (None, None)),
    # Who sings with ("cu" + a full name), and "(cu text)", leave the title; "(cu Tine)" is the title's.
    ('Pentru cine Ai venit? (cu Roxana Rus, Emanuel Coman, Sergiu Damian)', 'Andreea Damian',
     ('Pentru cine Ai venit?', 'Andreea Damian')),
    ('Mereu (cu Tine)', 'Elim', ('Mereu (cu Tine)', 'Elim')),
    # A part that is only a date goes; words before the title that are no name stay in it.
    ('Cuvantul lui Dumnezeu pentru astazi Ep.343 - 09 decembrie 2026', '3.MIERCURI Cuvantul AZI 09 decembrie',
     ('Cuvantul lui Dumnezeu pentru astazi Ep.343', None)),
    ('04 oct - drum (00:58)', '09:27', ('Drum', None)),
    ('Psalmul 115 - Psalmii', 'Psalmii', ('Psalmul 115', None)),
    # Noise before the title still goes: a year, a placeholder, a station's spot.
    ('2026.JINGLE SUNO - Numele lui e Isus (00:28)', '13:54', ('Numele lui e Isus', None)),
    # The album, then the song.
    ('Violeta vol.2 - Sunt mantuit', 'Violeta', ('Sunt mantuit', 'Violeta')),
])
def test_titles_put_right_since_the_rebuild(title, artist, expected):
    assert tidy(title, artist) == expected


@pytest.mark.parametrize('title, artist, expected', [
    ('Via lui Nabot - 1 Imparati 21 v1-16', 'Beniamin Cocar', 'talk'),        # a sermon on a passage
    ('Fara scuze - Romani 1 v18-20', 'Beniamin Cocar', 'talk'),
    ('1 Imparati 11', 'Citirea Bibliei', 'bible_reading'),
    ('Radio geografia -', '', 'programme'),
    ('Ioan 3:16', 'Elim', 'bible_reading'),       # unchanged: a title that is only a reference
    ('Har peste har', 'Elim', ''),
])
def test_what_is_not_a_song_since_the_rebuild(title, artist, expected):
    assert song_names.not_a_song(title, artist) == expected


def test_a_programmes_title_is_the_same_every_airing():
    assert song_names.programme_title('Cuvantul lui Dumnezeu pentru astazi Ep.343') == \
        'Cuvantul lui Dumnezeu pentru astazi'
    assert song_names.programme_title('La ordinea zilei - 7 August 2026') == 'La ordinea zilei'


@pytest.mark.parametrize('title, artist, expected', [
    ('Amazing Grace (feat. Rebecca St James)', 'for KING & COUNTRY', ('Amazing Grace', 'For KING & COUNTRY')),
    ('Din dragoste(2011)', 'Emanuel Murariu', ('Din dragoste', 'Emanuel Murariu')),
    ('Gandurile Tale (cu intro)', 'Sunny Tranca', ('Gandurile Tale', 'Sunny Tranca')),
    ('The First Noel (Instrumental)', 'Josh Wilson', ('The First Noel (Instrumental)', 'Josh Wilson')),
    ('Topic - Vremuri de incercare', 'Release', ('Vremuri de incercare', 'Release')),
    ('muzica crestina - 2017', 'ai mila isuse', (None, None)),
    ('Untitled project', '', (None, None)),
    ('Track-10', 'MARANATA', (None, None)),
])
def test_credits_years_and_placeholders(title, artist, expected):
    assert tidy(title, artist) == expected


@pytest.mark.parametrize('title, artist, expected', [
    ('Armonii de Weekend vineri 19-20(1)', 'PROMO', 'talk'),
    ('Mesajul Evangheliei', 'Radio Calea Spre Cer', 'talk'),      # the station's own, by the artist as sent
])
def test_promos_and_a_stations_own_are_not_songs(title, artist, expected):
    assert song_names.not_a_song(title, artist) == expected


@pytest.mark.parametrize('title, artist, expected', [
    ('Track No03', '', (None, None)),
    ('AudioTrack 02', 'Episodul 97', (None, None)),
    ('I Call Him Lord ft. Jonathan Zagrean', 'The Beuca Family', ('I Call Him Lord', 'The Beuca Family')),
    ('Darius Pasca feat Adriana Delia Noi te chemam', '', ('Darius Pasca feat Adriana Delia Noi te chemam', None)),
    ('The Ineloquent - Lord, I Need You (Cover feat. Alina Biro)', '08:40',
     ('Lord, I Need You (Cover feat. Alina Biro)', 'The Ineloquent')),
    ('Vrem sa Te serbam ()', 'Andrei Ciurdas', ('Vrem sa Te serbam', 'Andrei Ciurdas')),
    # A Romanian hyphen sent with spaces is one again; a dash between words stays.
    ('El ne - a iubit', 'Grupl Amos vol.1', ('El ne-a iubit', 'Grupl Amos')),
    ('Pregateste - te', 'Grupul Amos', ('Pregateste-te', 'Grupul Amos')),
    ('Într - o iesle doarme Isus', 'Dan Dumitrana', ('Într-o iesle doarme Isus', 'Dan Dumitrana')),
    ('Messis - a venit Craciunul', '', ('A venit Craciunul', 'Messis')),
    ('Cunoasterea lui Dumnezeu - o prioritate', 'Sorin Covaci', ('Cunoasterea lui Dumnezeu - o prioritate', 'Sorin Covaci')),
    ('Speranta / Veniti la Betlleem', 'Speranta vol.27', ('Veniti la Betlleem', 'Speranta')),
    ('untdelemn si apa vie, audio postat de mesagerul', 'daniel hirtie', ('Untdelemn si apa vie', 'Daniel Hirtie')),
])
def test_hyphens_credits_and_uploads(title, artist, expected):
    assert tidy(title, artist) == expected


@pytest.mark.parametrize('title, artist, expected', [
    ('Ma - ntorc acasa', 'Paradis vol.03', ('Ma-ntorc acasa', 'Paradis')),
    ('Surorile Gorgan _ Doamne sub a Ta aripa', '', ('Doamne sub a Ta aripa', 'Surorile Gorgan')),
])
def test_more_romanian_hyphens_and_underscored_separators(title, artist, expected):
    assert tidy(title, artist) == expected


def test_a_month_alone_is_a_title_a_date_is_not():
    assert song_names.not_a_song('March', 'San Francisco Ballet Orchestra') == ''
    assert song_names.not_a_song('Comori de intelepciune', '9 Decembrie') == 'programme'
    assert song_names.programme_title('2026.12.09 Stiri orele 6 si 8') == 'Stiri orele 6 si 8'


@pytest.mark.parametrize('title, artist, expected', [
    ('07-Intr-o noapte linistita', '07', ('Intr-o noapte linistita', None)),
    ('GRUP ELAH', 'Tu vorbesti cu inima mea', ('Tu vorbesti cu inima mea', 'Grup Elah')),
    ('AVA - Ziua Ta', 'colinde', ('Ziua Ta', 'AVA')),
    ('Cantari Vechi Speranta vol.02 Canta floare minunata', '', ('Canta floare minunata', 'Speranta')),
    ('Corul ingerilor', 'Elim', ('Corul ingerilor', 'Elim')),
])
def test_albums_groups_and_genres_sent_in_the_wrong_place(title, artist, expected):
    assert tidy(title, artist) == expected


def test_readings_and_devotionals_by_name():
    assert song_names.not_a_song('Cap  - Biblia NTR', 'Evanghelia dupa Ioan') == 'bible_reading'
    assert song_names.not_a_song('Joni and friends (ganduri devotionale)', 'Pasi prin credinta') == 'programme'


@pytest.mark.parametrize('title, artist, expected', [
    ('El - un nume al lui Dumnezeu', 'Richard Wurmbrand', ('El - un nume al lui Dumnezeu', 'Richard Wurmbrand')),
    ('Intr - un sat', 'Puiu Chibici', ('Intr-un sat', 'Puiu Chibici')),
    ('grupul ELDAD', 'Tu ai privit', ('Tu ai privit', 'Grupul ELDAD')),
    ('Grup Eldad Cerul priveste', 'Ryan Stevenson feat X', ('Grup Eldad Cerul priveste', 'Ryan Stevenson')),
])
def test_un_joins_only_a_preposition_and_groups_lead_with_a_capital(title, artist, expected):
    assert tidy(title, artist) == expected


@pytest.mark.parametrize('title, artist, expected', [
    ('Evanghelia dupa Ioan', 'Alin și Emima Timofte', ''),         # a song of that name
    ('Pasi prin credinta', 'Alina Haiduc', ''),
    ('august - Pasi prin credinta', 'Joni Eareckson Tada', 'talk'),
])
def test_gospels_and_devotionals_by_who_sends_them(title, artist, expected):
    assert song_names.not_a_song(title, artist) == expected


@pytest.mark.parametrize('title, artist, expected', [
    ('De - aceea Te laud', 'Mirela Ursulescu vol.1', ('De-aceea Te laud', 'Mirela Ursulescu')),
    ('Sa - L Slavim', 'Cristi Pascari Family', ('Sa-L Slavim', 'Cristi Pascari Family')),
    ('Isus - Te iubesc', 'Elim', ('Isus - Te iubesc', 'Elim')),
    ('Diana Scridon - Într-o iesle ne-nsemnata | Colind', 'Diana Scridon', ('Într-o iesle ne-nsemnata', 'Diana Scridon')),
    ('Saviour Of The World - Instrumental', 'Rivers & Robots', ('Saviour Of The World (Instrumental)', 'Rivers & Robots')),
    ('O, ce zi de Craciun', 'Elim', ('O, ce zi de Craciun', 'Elim')),
])
def test_capital_clitics_and_genre_tags(title, artist, expected):
    assert tidy(title, artist) == expected


def test_advertising_is_talk():
    assert song_names.not_a_song('PUBLICITATE', 'PUBLICITATE') == 'talk'


def test_a_known_artist_named_in_brackets_at_a_titles_end():
    assert song_names.tidy('What Child Is This (Barlowgirl )', '', lambda name: name == 'Barlowgirl') == (
        'What Child Is This', 'Barlowgirl')
    assert song_names.tidy('Isus e Domn (Live)', '', lambda name: False) == ('Isus e Domn (Live)', None)


@pytest.mark.parametrize('title, artist, expected', [
    ('Psalm 150 Creation', 'Scottish Festival Singers', ''),       # sung by a choir
    ('Psalmul 8', 'Continental Kids', ''),
    ('Psalmul 23', 'Bogdan Costea', 'bible_reading'),              # read by its reader
    ('Psalmul 121', 'Nicoleta Lary Adascălului', ''),              # sung
    ('Psalmul 143:10', 'Din Biblie', 'bible_reading'),
    ('Psalmul 5', 'Citirea Bibliei', 'bible_reading'),
    ('Psalmul 020', '', 'bible_reading'),
    ('Jingle 5 - RADIO 2', 'Station ID', 'talk'),
    ('ARMONIA-Liniste Spirituala', 'ID', 'talk'),
])
def test_psalms_sung_or_read_and_station_ids(title, artist, expected):
    assert song_names.not_a_song(title, artist) == expected


@pytest.mark.parametrize('artist', ['PUBLICITATE', 'Station ID', 'BG1 STATION ID', '2013 DEC', 'ID'])
def test_placeholders_are_no_artists(artist):
    assert song_names.not_an_artist(artist)


def test_a_band_named_by_a_year_stays_before_it_is_known():
    assert song_names.tidy('Intr-o iesle', '1907') == ('Intr-o iesle', '1907')
    assert song_names.tidy('Promo RadioSOS', '2024') == ('Promo RadioSOS', None)


@pytest.mark.parametrize('title, artist, expected', [
    ('ma pe stanca Ta - Speranta si Prietenii', 'Du', ('Du-ma pe stanca Ta', 'Speranta si Prietenii')),
    ('ai dat harul', 'Simina vol.3 -Mi', ('Mi-ai dat harul', 'Simina')),
    ('lea - Intalnirea decisiva', 'Papa Paul al VI', ('Intalnirea decisiva', 'Papa Paul al VI-lea')),
    ('mi inima - corul de copii SCLIPIRI', 'Schimba', ('Schimba-mi inima', 'Corul de copii SCLIPIRI')),
    ('mi plec genunchi', 'Jeanina Ivascu', ('Mi plec genunchi', 'Jeanina Ivascu')),    # a name: not rejoined
    ('intr o iesle mică', 'Izvorașul', ('Intr-o iesle mică', 'Izvorașul')),
    ('am o pace', 'elvis din barbulesti', ('Am o pace', 'Elvis din Barbulesti')),     # a name in small letters
    ('ai uitat ca', 'De ce', ('De ce-ai uitat ca', None)),
    ('a Nascut', 'Un Rege S', ('Un Rege S-a Nascut', None)),     # rve-viena-muzica's "Un Rege S - a Nascut"
    ("video clip maslinu", 'Dumnezeu a', ("Video clip maslinu", 'Dumnezeu a')),
    ('Un Mantuitor ni s-a dat - Sofia, Alin si Emima Timofte & TB Music | Colind', 'Alin si Emima Timofte',
     ('Un Mantuitor ni s-a dat', 'Alin si Emima Timofte')),
])
def test_a_title_split_at_its_hyphen_is_rejoined(title, artist, expected):
    assert tidy(title, artist) == expected


@pytest.mark.parametrize('title, artist, expected', [
    ('esti-necuprins-in-bunatate-master', '085', ('Esti necuprins in bunatate', None)),
    ('Nu-i-singur-iuda-vinovat', '', ('Nu-i singur iuda vinovat', None)),
    ('J-E-S-U-S', 'Elim', ('J-E-S-U-S', 'Elim')),
    ('A-scul-ta-rea', 'Amalia Decean', ('A-scul-ta-rea', 'Amalia Decean')),
    ('colind nou', 'O stea rắsare în depărtare', ('O stea răsare în depărtare', None)),
    ('un dor adinc mä arde', 'dobric', ('Un dor adinc mă arde', 'Dobric')),
    ('DE CINE SÄ MÄ TEM', 'Speranta', ('De cine să mă tem', 'Speranta')),
    ('Nacht und Träume', 'Franz Schubert', ('Nacht und Träume', 'Franz Schubert')),
    ('Isus e Domn', 'speranta si prietenii', ('Isus e Domn', 'Speranta si Prietenii')),
])
def test_file_names_stand_in_letters_genres_and_small_names(title, artist, expected):
    assert tidy(title, artist) == expected


@pytest.mark.parametrize('title, artist, expected', [
    ('n deznadejde', 'Nu te pierde-n deznadejde', ('Nu te pierde-n deznadejde', None)),
    ('(www.resursecrestine.ro)', '01 prin incercari', ('Prin incercari', None)),
    ('013 Dumnezeu îl ajuta pe Ghedeon', 'POV.D.S.', ('Dumnezeu îl ajuta pe Ghedeon', 'POV.D.S.')),
    ('Pe - un pătul', 'Corul de copii Celest', ('Pe-un pătul', 'Corul de copii Celest')),
    ('COLIND - Vino si tu la iesle', 'Emanuela Birte', ('Vino si tu la iesle', 'Emanuela Birte')),
    ('054 (HAINE SPECIALE)', 'DZPC', ('HAINE SPECIALE', 'DZPC')),
])
def test_more_station_quirks(title, artist, expected):
    assert tidy(title, artist) == expected


@pytest.mark.parametrize('title, artist, expected', [
    ('Refugiu si putere', 'Episodul 166', 'talk'),
    ('ITINERAR BIBLIC', '', 'talk'),
    ('Lecturi biblice', '', 'talk'),
    ('Tabloul neterminat - Moise Diță', 'Un gând pentru suflet', 'programme'),
    ('Har prin Cuvant - Imparatul implineste profetia 1.1', 'John MacArthur', 'talk'),
])
def test_more_programmes_and_talk(title, artist, expected):
    assert song_names.not_a_song(title, artist) == expected


@pytest.mark.parametrize('name, expected', [
    ('AURICA MURASAN', 'Aurica Murasan'),
    ('aurica murasan', 'Aurica Murasan'),
    ('GRUPUL BETEL WORSHIP CLUJ', 'Grupul Betel Worship Cluj'),
    ('ADI KOVACI SI DODO DANCIU', 'Adi Kovaci si Dodo Danciu'),
    ('TB MUSIC', 'TB Music'),
    ('LA CRUCEA TA', 'La Crucea Ta'),
    ('BBSO', 'BBSO'),
    ('B.B.S.O. CLUJ', 'B.B.S.O. Cluj'),
    ('SPERANTA', 'Speranta'),
    ('Grupul ELDAD', 'Grupul ELDAD'),          # written by hand: kept
])
def test_a_name_in_one_case_takes_a_names_capitals(name, expected):
    assert song_names.name_case(name) == expected


@pytest.mark.parametrize('title, artist, expected', [
    ('a chemat - Tinerii Betel Tg. Mures', 'Domnul ne', ('Domnul ne-a chemat', 'Tinerii Betel Tg. Mures')),
    ('el totul mi - e mie', 'daniel negrea', ('El totul mi-e mie', 'Daniel Negrea')),
    ('Kate, Tessa & Emma Repede - A venit Isus', 'Emma Repede', ('A venit Isus', 'Emma Repede')),
    ('Beni Buble - Cântări Vechi', 'Un drum, o cale', ('Un drum, o cale', 'Beni Buble')),
    ('Gabriel Gorcea - Gabriel Gorcea si Prietenii', 'Cand te opresti si bati la',
     ('Cand te opresti si bati la', 'Gabriel Gorcea')),
    ('Adi Kovaci - Puterea Crucii', 'Elim Harmony', ('Adi Kovaci - Puterea Crucii', 'Elim Harmony')),   # a name
    # "o" starts too many titles to rejoin; the words before " - " are no credit to drop
    ('o zi, vine-o zi - Alin si Emima Timofte', 'Vine', ('O zi, vine-o zi - Alin si Emima Timofte', 'Vine')),
    ('e vindecare - Andreas Magda', 'Isus mi', ('Isus mi-e vindecare', 'Andreas Magda')),
    ('om inalta - Catalin si Ramona Lup', 'Ce minunat ne', ('Ce minunat ne-om inalta', 'Catalin si Ramona Lup')),
    ('fiecare strop de rouä', 'aurica mura\u0308san', ('Fiecare strop de rouă', 'Aurica Murăsan')),
])
def test_clitic_endings_credits_and_songs_sent_as_the_artist(title, artist, expected):
    assert tidy(title, artist) == expected


@pytest.mark.parametrize('title, artist, expected', [
    ('“Ce frumoase îți sunt picioarele (9 dec.)”', 'Traian Dorz', ('Ce frumoase îți sunt picioarele', 'Traian Dorz')),
    ('Oana Fisca', 'Iti multumesc, Isus', ('Iti multumesc, Isus', 'Oana Fisca')),       # sent the other way around
    ('Joy To The World', 'for KING & COUNTRY', ('Joy To The World', 'For KING & COUNTRY')),
    ('Sing Your Praise To The Lord', 'Amy Grant', ('Sing Your Praise To The Lord', 'Amy Grant')),
    ('Filipeni 4:6,7', '', ('Filipeni 4:6, 7', None)),
    ('Doamne,Tu esti bun', 'Elim', ('Doamne, Tu esti bun', 'Elim')),
    ('10,000 Reasons', 'Matt Redman', ('10,000 Reasons', 'Matt Redman')),
    ('Dream On', 'Larnelle Harris, Jon Mohr, Bill Gaither', ('Dream On', 'Larnelle Harris, Jon Mohr, Bill Gaither')),
    ('Ramai pe 101,7 FM', 'Radio SOS', ('Ramai pe 101,7 FM', None)),
    ('L laudam - Grupul Eldad', 'Veniti sa', ('Veniti sa-L laudam', 'Grupul Eldad')),
])
def test_quotes_commas_and_titles_sent_as_the_artist(title, artist, expected):
    assert tidy(title, artist) == expected


@pytest.mark.parametrize('title, artist, expected', [
    ('“Ce frumoase îți sunt picioarele (9 dec.)”', 'Traian Dorz', 'talk'),     # a day's meditation
    ('Avanpremiera_03_1', '', 'talk'),
    ('Cadouri fara Hristos = 0', 'David Jeremiah', 'talk'),
])
def test_dated_readings_previews_and_sermons(title, artist, expected):
    assert song_names.not_a_song(title, artist) == expected


@pytest.mark.parametrize('title, artist, expected', [
    ('L Laudam', 'Haideti sa', ('Haideti sa-L Laudam', None)),          # rve-viena-muzica's "sa - L"
    ('I Can Only Imagine', 'Amy Grant', ('I Can Only Imagine', 'Amy Grant')),
    ('Este Oare Iertare.', '', ('Este Oare Iertare', None)),
    ('Iertat...', 'Saron', ('Iertat...', 'Saron')),
])
def test_a_capital_piece_rejoins_and_a_trailing_period_goes(title, artist, expected):
    assert tidy(title, artist) == expected


@pytest.mark.parametrize('a, b, keep', [
    ('Peste Pmânt', 'Peste Pământ', 'Peste Pământ'),            # rve-hunedoara drops ă, ș, ț
    ('Sfânt eti', 'Sfânt ești', 'Sfânt ești'),
    ('Clopote rasuna (The Bells)', 'Clopote răsună', 'Clopote răsună'),
    ('I Am Joseph', 'I Am Joseph (God Is With Us)', 'I Am Joseph'),
    ('The Heart of Christmas', 'The Hope of Christmas', None),   # two songs
    ('Psalmul 23', 'Psalmul 24', None),
])
def test_one_song_with_a_subtitle_or_letters_dropped(a, b, keep):
    assert song_names.one_song(a, b) == keep


@pytest.mark.parametrize('title, artist, expected', [
    ('Ati auzit buna vestire', 'Speranta vol', ('Ati auzit buna vestire', 'Speranta')),
    ('Veniti la ape', 'Excelsis Noul Album', ('Veniti la ape', 'Excelsis')),
    ('Ocean', 'Bethel Music', ('Ocean', 'Bethel Music')),          # "Music" is part of a name
    ('2 Corinteni 06', '47', ('2 Corinteni 06', None)),
    ('Speranta vol - Mi-e asa de', 'Speranta vol', ('Mi-e asa de', 'Speranta')),
    ('Glorie', 'TB Music', ('Glorie', 'TB Music')),
    ('13 De-as fi fost', '312', ('De-as fi fost', None)),
    ('Familia Mihai Music', '/', ('Familia Mihai Music', None)),
    ('Pruncul Salvator2020', 'Silo', ('Pruncul Salvator', 'Silo')),
    ('e dor de soare', 'Miracole - Mi', ('Mi-e dor de soare', 'Miracole')),
])
def test_album_words_numbers_and_glued_years(title, artist, expected):
    assert tidy(title, artist) == expected


def test_the_news_by_any_name_is_talk():
    assert song_names.not_a_song('Stirile orei 08', 'IN DIRECT') == 'talk'
    assert song_names.not_an_artist('MIX')


KNOWN = {'Speranta', 'Betania Kids Choir', 'Grupul Eldad'}.__contains__


@pytest.mark.parametrize('title, artist, expected', [
    ('Misiunea Eldad', "''Glorie LUI'' | Grupul Eldad | LIVE | Eldad Music", ("Glorie LUI", 'Grupul Eldad')),
    ('Bethesda Choir - Night of Carols 2024', 'Ce minune Mare!', ('Ce minune Mare!', 'Bethesda Choir')),
    ('Speranta vol.04 La ce folos', '', ('La ce folos', 'Speranta')),
    ('Cantari Vechi Speranta vol.02 Canta floare minunata', '', ('Canta floare minunata', 'Speranta')),
    ('Unknown Album vol.3 Pace', '', ('Pace', None)),
    ("12 How Deep The Father's Love For Us", 'Various Artists', ("How Deep The Father's Love For Us", None)),
    ('2 Timotei 03', 'www.rvesv.ro', ('2 Timotei 03', None)),
    ('Betania Kids Choir', 'PUTEREA DRAGOSTEI', ('Puterea dragostei', 'Betania Kids Choir')),
    ('NARCISA GROZE', '', ('NARCISA GROZE', None)),
    ('1 Cronici cap 16', '1 Cronici', ('1 Cronici cap 16', None)),
    ('Grup Elah | COLIND | Official Video', 'Oare ti-ai deschis inima', ('Oare ti-ai deschis inima', 'Grup Elah')),
    ('UniSong – Domn al Domnilor | Cântare de laudă | Live', 'Speranța TV', ('Domn al Domnilor', 'UniSong')),
    ('Unknown Artist - Bunatatea Ta | Grupul Eldad | LIVE', '08:31', ('Bunatatea Ta', 'Grupul Eldad')),
    ('Eurovision 2026 - Nebunie si extaz - Eurovision', 'Nebunie si extaz', None),
    ('Aprinde - Aprinde-ma ISUSE" | Grupul Eldad | LIVE', '16:28', ('Aprinde-ma ISUSE', 'Grupul Eldad')),
    ('Am cunoscut iubirea - Corneliu Secrieri', '', ('Am cunoscut iubirea', 'Corneliu Secrieri')),
    ('Ce bun ai fost o, Domnul meu cu mine -Familia Mocanu | LIVE | Kapfenberg', '',
     ('Ce bun ai fost o, Domnul meu cu mine', 'Familia Mocanu')),
    ('NOU!!! Fratii Lihoni - Zi de zi, clipita de clipita 2019', 'fratii lihoni', None),
])
def test_videos_concerts_albums_and_tracks_sent_by_stations(title, artist, expected):
    result = song_names.tidy(title, artist, is_artist=KNOWN)
    assert result == expected if expected else result[1] not in ('Eurovision 2026', 'NOU!!! Fratii Lihoni')


def test_a_cds_track_named_in_romanian_is_no_title():
    assert tidy('Pista 8', 'Unknown Artist') == (None, None)


@pytest.mark.parametrize('title, artist', [
    ('Uneori, Dumnezeu nu indeparteaza slabiciunea', 'Gânduri teologice'),
    ('09 Decembrie 2026', 'Actualitatea religioasa'),
    ('Momentele creatiei 350 Cum se vindeca ranile', ''),
])
def test_placeholders_and_programmes_are_no_songs(title, artist):
    assert song_names.not_a_song(title, artist)


@pytest.mark.parametrize('title, artist, expected', [
    ('cu haina iubirii s - acopăr mereu', 'beni cibu', ('Cu haina iubirii s-acopăr mereu', 'Beni Cibu')),
    ('Jesus Is Coming Soon (Alvis Barnett)', 'Various', ('Jesus Is Coming Soon', 'Alvis Barnett')),
    ('Shout to the Lord (Radio Edit)', 'Various Artists', ('Shout to the Lord (Radio Edit)', None)),
    ('Jesus Is Coming Soon (Alvis Barnett)', '', ('Jesus Is Coming Soon (Alvis Barnett)', None)),
    ('Christmas Hymns Track 01', '', (None, None)),
    ('Speranta', 'Speranta', (None, None)),
    ('Asa cum sunt', 'Asa cum sunt', ('Asa cum sunt', None)),
    ('Tu esti raza mea de soare Track 10', 'Puiu si Beni Chibici', ('Tu esti raza mea de soare', 'Puiu si Beni Chibici')),
    ('Awesome God (Your Voice)', 'Various Artists', ('Awesome God (Your Voice)', None)),
    ('Iubirea (Corinteni 13 1)', 'Unknown Artist', ('Iubirea (Corinteni 13 1)', None)),
])
def test_more_of_what_stations_send(title, artist, expected):
    assert tidy(title, artist) == expected


@pytest.mark.parametrize('title, artist', [
    ('Conferinta - Pastorind o inima de copil 2', 'Tedd Tripp'),
    ('MC 905 Ceva ce mamele au stiut', '3.MIERCURI MOMENTELE 905'),
    ('UniversulCopilariei.56 Pe pisc', ''),
    ('Casuta cu povesti', '3.MIERCURI'),
    ('In tara povestilor', 'Ep 3'),
])
def test_conferences_and_childrens_stories_are_talk(title, artist):
    assert song_names.not_a_song(title, artist)


@pytest.mark.parametrize('title, artist, expected', [
    ('7 În Ziua Ntâi A Săptămânii', 'Grup Golgota', ('În Ziua Ntâi A Săptămânii', 'Grup Golgota')),
    ('7 Zile', 'Grup Golgota', ('7 Zile', 'Grup Golgota')),
    ('E Craciun cu - adevarat!', 'Alin si Florina Jivan', ('E Craciun cu-adevarat!', 'Alin si Florina Jivan')),
    ('Uvertura The Spirit of Christmas (Medley)', 'Instrumentala', ('Uvertura The Spirit of Christmas (Medley)', None)),
    ('Volum 2 Track 03', 'Corul de tineri Bosanci', (None, None)),
    ('Paradis', 'Paradis vol.03', (None, None)),
])
def test_the_watchs_third_batch(title, artist, expected):
    assert tidy(title, artist) == expected


def test_a_song_live_at_a_conference_is_a_song_and_a_conference_is_talk():
    assert not song_names.not_a_song('Mila Sa ( cu Corul de tineri BN, Live la Conferinta Nationala)', 'Alin si Emima Timofte')
    assert song_names.not_a_song('Conferinta - Pastorind o inima de copil 2', 'Tedd Tripp')
    assert song_names.not_a_song('Atlasul lumii vii -', '')
    assert song_names.not_a_song('Betel Alcala LIVE', '')
    assert song_names.not_a_song('Isus a spus', 'Ioan 7.37b-38')


@pytest.mark.parametrize('title, expected', [
    ('The Water Of Life %', 'The Water Of Life'),       # radio-old-christian-radio
    ('Trust in the Lord (Proverbs 3:5-6) %', 'Trust in the Lord (Proverbs 3:5-6)'),
    ('Te laud.mp3', 'Te laud'),
    ('La miezul noptii.wma', 'La miezul noptii'),
    ('100%', '100%'),
])
def test_marks_a_stations_software_adds_go(title, expected):
    assert tidy(title, 'The Wilds Men Quartet')[0] == expected


def test_a_song_sung_live_is_a_song():
    assert not song_names.not_a_song('Amen Live', 'Steven Curtis Chapman')
    assert not song_names.not_a_song('Ce dulce esti al rugii ceas LIVE', 'Grupul Eldad')
    assert not song_names.not_a_song('BBSO - Psalmul Live', '')


@pytest.mark.parametrize('title, artist, expected', [
    ('02', 'Speranta', (None, None)),
    ('Grup barbatesc Fratii Prisacariu I Cum sa nu-L cantam pe Domnul', '', ('Cum sa nu-L cantam pe Domnul', 'Grup barbatesc Fratii Prisacariu')),
    ('Here I Am to Worship', '', ('Here I Am to Worship', None)),
])
def test_the_watchs_fourth_batch(title, artist, expected):
    assert tidy(title, artist) == expected


@pytest.mark.parametrize('title, artist, kind', [
    ('MARGARITARE NOU 73 miercuri', '', 'talk'),
    ('Meserie fără diplomă', '', 'talk'),
    ('Meserie fr diplom', '', 'talk'),
    ('39, Biblia', 'Psalmul', 'bible_reading'),
])
def test_programmes_and_readings_of_the_fourth_batch(title, artist, kind):
    assert song_names.not_a_song(title, artist) == kind


@pytest.mark.parametrize('title, artist, expected', [
    ("Traditional / Arr. Davies: The Holly and the Ivy", "Traditional, Choir of King's College, Cambridge",
     ('The Holly and the Ivy', "Choir of King's College, Cambridge")),
    ('EU VIN CURAND / EU VIN CURAND', 'Puiu Chibici', ('Eu vin curand', 'Puiu Chibici')),
    ('Happy Holiday / The Holiday Season', 'Andy Williams', ('Happy Holiday / The Holiday Season', 'Andy Williams')),
    ('Riana & Raisa Hodorog', 'Cor de ingeri canta', ('Cor de ingeri canta', 'Riana & Raisa Hodorog')),
])
def test_the_watchs_fifth_batch(title, artist, expected):
    assert tidy(title, artist) == expected


@pytest.mark.parametrize('title, artist', [
    ('Mesaj biblic - Andrei Popescu', 'Adevaratii credinciosi'),
    ('Biblia pas cu pas 50 - Mesajul 050 - Substitutul nostru', '03 MIERCURI'),
    ('Civilizatii paralele', ''),
])
def test_more_programmes_are_talk(title, artist):
    assert song_names.not_a_song(title, artist)


@pytest.mark.parametrize('title, artist, expected', [
    ('Vestea buna - Vestea buna', 'Maranata', ('Vestea buna', 'Maranata')),
    ('Cristian Vaduva', '10', ('Cristian Vaduva', None)),
    ('Alin Timofte', '10', (None, None)),
])
def test_the_watchs_sixth_batch(title, artist, expected):
    assert tidy(title, artist) == expected


def test_verses_and_verse_programmes_are_talk():
    assert song_names.not_a_song('fii gata sa pui in practica ce ai invatat - matei 28.18.20', 'capacitatea de a invata')
    assert song_names.not_a_song('105', 'GioeleN VersetPsalmul 119')


@pytest.mark.parametrize('title, artist', [
    ('Când las din mână harfa - Traian Dorz', 'Cuvântul la vremea potrivită'),
    ('Raspandind mireasma crinului din vai - 08 _ Cand Duhul Domnului', 'Crinisor Stefan'),
    ('pcp 2598 Mecanicul 10 02 2026', ''),
    ('Lumină pe cărarea vieții', 'Lumina pe cararea vietii'),
])
def test_the_watchs_seventh_batch_is_talk(title, artist):
    assert song_names.not_a_song(title, artist) == 'talk'


def test_a_title_split_inside_its_brackets_is_joined_again():
    assert tidy('TI AMINTE)', 'DZPC - 079 (ASCULTA SI ADU') == ('Asculta si adu-ti aminte', 'DZPC')


def test_a_stations_signal_is_no_song():
    assert song_names.not_a_song('SEMNAL Tatal nostru', 'Unknown Artist')


@pytest.mark.parametrize('a, b, keep', [
    ('El s', 'El s-a nascut', 'El s-a nascut'),
    ('Speranta s', 'Speranta s a nascut', 'Speranta s a nascut'),
    ('El', 'El s-a nascut', None),
])
def test_a_title_cut_at_an_elision_is_the_whole_one(a, b, keep):
    assert song_names.one_song(a, b) == keep


def test_an_artist_starts_with_a_capital():
    assert tidy('Sarbatorile au sosit', 'rromii din Bacesti') == ('Sarbatorile au sosit', 'Rromii din Bacesti')


@pytest.mark.parametrize('title, artist, kind', [
    ('Faptele Apostolilor 23', 'www.rvesv.ro', 'bible_reading'),
    ('Decembrie 10 - S-a sfârșit', 'J. R. Miller', 'programme'),
    ('Noiembrie 07 - Umblarea mea zilnică', 'A. W. Tozer', 'programme'),
    ('10.12. dev 2021 mt1', 'Viața înseamnă mai mult', 'programme'),
    ('Mai aproape de Tine', 'Grupul Betel', ''),
])
def test_readings_named_by_book_or_day(title, artist, kind):
    assert song_names.not_a_song(title, artist) == kind


@pytest.mark.parametrize('title, artist, expected', [
    ('El S a născut', 'CSCET', ('El S-a născut', 'CSCET')),
    ('Intr o iesle s a născut Isus', 'Nicu și Margareta Drăghici', ('Intr-o iesle s-a născut Isus', 'Nicu și Margareta Drăghici')),
    ('Nimeni n a adus', 'Grupul Betel', ('Nimeni n-a adus', 'Grupul Betel')),
    ('Mi e dor de Tine', 'Grupul Betel', ('Mi-e dor de Tine', 'Grupul Betel')),
    ('Spune mi', 'Grupul Betel', ('Spune-mi', 'Grupul Betel')),
    ('It s a Bright Day', 'Noblesse', ("It's a Bright Day", 'Noblesse')),
    ("There's a Higher Power", 'James Easter', ("There's a Higher Power", 'James Easter')),
    ('In Tine ma incred', 'Alin Timofte', ('In Tine ma incred', 'Alin Timofte')),
    ('Tu-mi ești refugiul', 'Cătălin și Ramona Lup', ('Tu-mi ești refugiul', 'Cătălin și Ramona Lup')),
])
def test_hyphens_a_station_sent_as_spaces_come_back(title, artist, expected):
    assert tidy(title, artist) == expected


@pytest.mark.parametrize('title, expected', [
    # Sent by rve-hunedoara and radio-flacara-rusaliilor, whose software has no ă, ș or ț (December 2026).
    ('Vin Srbtorile De Crciun', 'Vin Sărbătorile De Crăciun'),
    ('Isus S-A Nscut', 'Isus S-A Născut'),
    ('Nu-l prsi pe ISUS', 'Nu-l părăsi pe ISUS'),
    ('Clopote rsun', 'Clopote răsună'),
    ('În cer i pe pmânt e srbtoare', 'În cer și pe pământ e sărbătoare'),
    ('S dm de veste', 'Să dăm de veste'),
    ('Fr de Tine nu pot', 'Fără de Tine nu pot'),
    ('Crciun i-a adus', 'Crăciun i-a adus'),         # "i-a" is a word
    # Words that are words without the letters stay: song_variants finds them in other songs' names.
    ('O noapte sfânt', 'O noapte sfânt'),
    ('Tu esti bun', 'Tu esti bun'),
    ('Colind', 'Colind'),
    # Not a Romanian word, an abbreviation, letters a server turned into "?", a title that has the letters.
    ('Zaph Schastya RU', 'Zaph Schastya RU'),
    ('Darius si fr.Emanuel', 'Darius si fr.Emanuel'),
    ('?tefan Ru?ulschi', 'Ștefan Ru?ulschi'),
    ('Isus s-a născut fr', 'Isus s-a născut fr'),
    ('Joy To The World', 'Joy To The World'),
    ('I Can Only Imagine', 'I Can Only Imagine'),
])
def test_letters_a_stations_software_left_out_come_back(title, expected):
    assert tidy(title, 'Diana Pup') == (expected, 'Diana Pup')


def test_a_word_spelled_letter_by_letter_is_one_word():
    assert tidy('E M A N U E L', 'Frații Ursaciuc') == ('Emanuel', 'Frații Ursaciuc')


def test_a_file_copys_number_glued_to_the_title_goes_a_part_stays():
    assert tidy('Voi toți din orice colț al lumii(1)', 'Viorel Bar')[0] == 'Voi toți din orice colț al lumii'
    assert tidy('Peceti de durere (2)', 'Elim')[0] == 'Peceti de durere (2)'


def test_a_music_databases_number_after_a_name_goes():
    assert tidy('Doamne Tu', 'David Lela (2)') == ('Doamne Tu', 'David Lela')


def test_an_abbreviated_book_starts_a_reading_but_not_a_songs_verse():
    assert song_names.not_a_song('1 Cor. 16 v. 14', 'Primii pasi cu Eva') == 'bible_reading'
    assert song_names.not_a_song('Trust in the Lord (Prov. 3 v. 5-6)', 'Songtime Kids') == ''


def test_a_stations_own_name_as_artist_gives_the_known_artist_at_the_end_or_none():
    known = lambda name: song_names._folded(name).strip() in {'casting crowns', 'caleb and kelsey'}
    assert song_names.tidy('Joy to the World - Casting Crowns - Casting Crowns', '9Fm', is_artist=known) == ('Joy to the World', 'Casting Crowns')
    assert song_names.tidy('Medley - Good Good Father - Caleb and Kelsey', '9Fm', is_artist=known) == ('Medley - Good Good Father', 'Caleb and Kelsey')
    assert song_names.tidy('Tanar cu mintea intreaga - Bucuria - Advent', '9Fm', is_artist=known) == ('Tanar cu mintea intreaga - Bucuria - Advent', None)


def test_music_a_station_labels_radio_is_a_song():
    assert song_names.not_a_song('Gabriel Buzguta -Calator esti suflet', 'Muzica Radio') == ''
    assert tidy('Gabriel Buzguta -Calator esti suflet', 'Muzica Radio') == ('Calator esti suflet', 'Gabriel Buzguta')
    assert song_names.not_a_song('RF station id', 'RADIO FILADELFIA') == 'talk'


def test_a_tilde_between_title_and_singer_splits_like_a_dash():
    assert tidy('In zile grele de-ncercari ~ Tabita Ianc', '') == ('In zile grele de-ncercari', 'Tabita Ianc')
    assert tidy('Familia Maftei ~ E viu Mesia', '') == ('E viu Mesia', 'Familia Maftei')


def test_a_releases_new_and_year_after_a_title_goes():
    known = lambda name: song_names._folded(name).strip() == 'familia petrean'
    assert song_names.tidy('Rasună cerul | Familia Petrean ~ Nou 2025', '', is_artist=known) == ('Rasună cerul', 'Familia Petrean')
    assert tidy('Onisim Grab | Sus strajere ! NOU 2024', '')[0] == 'Sus strajere!'
    assert tidy('Colind nou 2017', 'Florin Stefan')[0] == 'Colind nou 2017'


@pytest.mark.parametrize('title, artist, expected', [
    ('Astazi este ziua secerisului (128 kbps)', 'Pastor Ilie', ('Astazi este ziua secerisului', 'Pastor Ilie')),
    ('Joy To The World (2006 Remaster)', 'Nat King Cole', ('Joy To The World', 'Nat King Cole')),
    ('Good King Wenceslas (Remastered 2019)', 'Bing Crosby', ('Good King Wenceslas', 'Bing Crosby')),
    ('Deck the Halls - Remastered 1998', 'Mario Lanza', ('Deck the Halls', 'Mario Lanza')),
    ('Mp3 @192 kbps', 'Mary Did You Know', ('Mary Did You Know', None)),
    ('MP3 at 192kbps', '', (None, None)),
    ('mp3 @192 kbps', '12 Audio Track', (None, None)),
    ('MP# at 192kbps', '06 go tell it on the mount', ('Go tell it on the mount', None)),
])
def test_words_about_the_file_go(title, artist, expected):
    assert tidy(title, artist) == expected


def test_official_alone_in_brackets_goes():
    assert tidy('E Minunatul Har (Official)', 'Elim Harmony')[0] == 'E Minunatul Har'
    assert tidy('Maranatha Music - O NOAPTE SENINA [Official]', 'Florin C. Modog')[0].endswith('SENINA')


def test_a_players_unknown_album_names_no_song():
    assert tidy('Unknown Album (12/2/2007 12:12', 'Track 10') == (None, None)
    assert tidy('ADI GLIGA - Unknown Album', '') == (None, None)


def test_a_volume_album_and_track_number_before_a_title_go():
    assert tidy('Vol. 6 - Bucuria Craciunului - 09 - Sarbatoritul nu e-n iesle', 'Ruben Filoti') == (
        'Sarbatoritul nu e-n iesle', 'Ruben Filoti')


def test_a_numbered_song_sent_as_the_artist_beside_a_placeholder_is_the_title():
    assert tidy('Track 01', '01. de vrei, iubite') == ('De vrei, iubite', None)
    assert tidy('Track 10', 'Unknown Artist') == (None, None)


def test_an_hour_is_talk_a_longer_number_is_not():
    assert song_names.not_a_song('Ora 7', '') == 'talk'
    assert song_names.not_a_song('Ora 1201', 'Lacramioara Asandoaie') == ''
