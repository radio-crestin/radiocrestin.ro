"""A station's song title and artist, put right where a rule can tell what went wrong.

Every source of now playing (the Celery scrapers, the streaming pods) sends a title and an artist;
both go through `tidy` before a song is looked up or made (song_variants.py). The rules come from the
songs table in December 2026 (242,064 rows, one in three broken), each with the row that showed it:

- a clock time as the artist and the song in the title: "22:59" | "GABI_ILUT - Dragoste_de_Tata (03:45)";
- the artist inside the title, after any dash or bar: "Adriana Stoica- Du te la El la cruce",
  "Coca Saroni-Ești pregătit să zbori", "Manu Negrea | Ne-om vedea la rapire";
- track numbers and durations: "17. As fi dorit", "03 In neagra noapte", "Otto Pascal - 11 - Hai sa ne unim (04:18)";
- the album in the artist: "Speranta pentru copii Vol.7", "CD4" | "7.Dorin Cazacu- E o zi";
- title and artist swapped, told by the album marks the title carries ("Cornelia, Mirela și Tabita
  URSULESCU- nr.3, vol.8, 2022." | "AȘA E DRUMUL POCĂINȚEI") or by which of the two is a known artist
  ("Betel Worship Cluj" | "Tu esti bun"), or a known artist starting a title that has none
  ("Irina Radis Aleluia e cantarea mea");
- the artist repeated in the title: "Puiu Chibici & Grupul Mesia - Israel";
- spacing around punctuation: "Sunny Tranca ,Cristina Chirigut și RPC Kid", "Razvan Reste,Dodo Danciu&Sarah Handaric";
- the letters a station's server lost, sent as "?" or as pieces of their bytes (rve-viena: "Nu va teme?i", "Astazi
  vin ?i"; "VestiČ?i azi pretutindeni"), put back where only one letter makes a Romanian word (`_lost_letters_back`,
  assets/romanian_words.txt): not "î?i" ("îți", "își"), "?i-am", a word we do not know, nor a "?" after a word. In
  names they are found in the names we have (song_variants.py);
- ă, ș and ț a station's software left out, its code page lacking them (rve-hunedoara: "Vin Srbtorile De Crciun"),
  put back in words that are no words without them (`_letters_back`, assets/lost_letter_words.txt);
- the Name in the Orthodox spelling: we write "Isus", endings and case kept ("Iisuse, Tu ești viața mea"), in
  titles only (an artist's name is theirs); the lyrics worker writes it the same way (its text.house_spelling);
- text a server encoded wrong (`repaired`), as the songs played in the week to December 9, 2026 showed it:
  "PersonalitÄ?È?i", "Childrenâ€™s", "Taina inimii \x96 Naomi si George Vartej", "Canta\ufffdi",
  "Lucian &amp;Adelina", "Veniţi" (cedilla), "Noapte Sfântã", "(www.iertare.ro)", "VENITI SA NE INCHINAM".

What no rule can tell (a swap between two unknown names, lost diacritics) is left to the lyrics
worker, which renames the song after it has heard it (song_recordings.py).
"""
import functools
import html
import itertools
import re
import unicodedata
from pathlib import Path
from typing import Callable, Optional

# A letter a server certainly lost, while its word is looked up (_lost_letters_back); private-use characters, that no
# station sends. LOST_COMMA: "ș" or "ț"; LOST_HAT: "â" or "î"; LOST_LETTER: any of ours.
LOST_COMMA, LOST_HAT, LOST_LETTER = '\ue000', '\ue001', '\ue002'
LOST = {'?': 'ăâîșț', LOST_COMMA: 'șț', LOST_HAT: 'âî', LOST_LETTER: 'ăâîșț'}
# UTF-8 read as Windows-1252 or Windows-1250 (Central European), sequence by sequence: a whole string is undone at
# once (_decoded), but a server that also lost bytes leaves pieces ("PersonalitÄ?È?i", "CĂ˘Č?tigaČ?i").
MOJIBAKE = {
    'Ä\x83': 'ă', 'Äƒ': 'ă', 'Ä\x82': 'Ă', 'Ä‚': 'Ă', 'Ã¢': 'â', 'Ã‚': 'Â', 'Ã®': 'î', 'ÃŽ': 'Î',
    'È\x99': 'ș', 'È™': 'ș', 'È\x98': 'Ș', 'È˜': 'Ș', 'È\x9b': 'ț', 'È›': 'ț', 'È\x9a': 'Ț', 'Èš': 'Ț',
    'ÅŸ': 'ș', 'Åž': 'Ș', 'Å£': 'ț', 'Å¢': 'Ț', 'Ã©': 'é', 'Ã¨': 'è', 'Ã¡': 'á', 'Ã¶': 'ö', 'Ã¼': 'ü',
    'â€™': '’', 'â€˜': '‘', 'â€œ': '“', 'â€\x9d': '”', 'â€“': '–', 'â€”': '—', 'Ä?': 'ă', 'È?': LOST_COMMA, 'Ã?': LOST_HAT,
    'Č™': 'ș', 'Č\x98': 'Ș', 'Č›': 'ț', 'Čš': 'Ț', 'Č?': LOST_COMMA, 'Ĺź': 'ș', 'Ĺž': 'Ș', 'ĹŁ': 'ț', 'Ĺ˘': 'Ț',
    'Ă˘': 'â', 'Ă‚': 'Â', 'Ă®': 'î', 'ĂŽ': 'Î',
}
MOJIBAKE_RE = re.compile('|'.join(re.escape(piece) for piece in sorted(MOJIBAKE, key=len, reverse=True)))
# "Ă?ngeri", "Ă?mpărat": the first byte of "â" or "î", not the "Ă" of a question in capitals ("ACASĂ?").
LOST_HAT_PIECE = re.compile(r'(?<![A-ZĂÂÎȘȚ])Ă\?(?=[^\W\d_])')
# Windows-1252 punctuation read as Latin-1 control characters; other control characters are dropped.
CONTROL = {'\x91': '‘', '\x92': '’', '\x93': '“', '\x94': '”', '\x96': '–', '\x97': '—'}
CONTROL_RE = re.compile(r'[\x00-\x1f\x7f-\x9f]')
CEDILLA = str.maketrans({'ş': 'ș', 'Ş': 'Ș', 'ţ': 'ț', 'Ţ': 'Ț', 'ã': 'ă', 'Ã': 'Ă'})
WEB_ADDRESS = re.compile(r'\(?\b(https?://|www\.)\S+?\)?(?=\s|$|\))\)?', re.IGNORECASE)

CLOCK = re.compile(r'\d{1,2}[:.]\d{2}')
DURATION = re.compile(r'\s*\(\d{1,2}:\d{2}\)\s*$')
LEADING_CLOCK = re.compile(r'^\d{1,2}:\d{2}\s+')
# "17. ", "7.Dorin", "03 ", "11 - ", "@ ": a track number (not "10.000 motive", "12 Apostoli", "1907").
TRACK_NUMBER = re.compile(r'^(\(\d{1,3}\)\s*|\d{1,3}\s*[.)]\s*(?=\D)|0\d{1,2}\s+|\d{1,3}\s+-\s+|\d{1,3}-(?=[A-ZĂÂÎȘȚ])|@\s*)')
# Words Romanian writes with a hyphen before the next ("Mi-e", "Nu-i", "S-a", "Ți-am", "Mă-ncred"): sent as the
# artist, with the rest of the title starting small, the title was split there.
HYPHENED_WORDS = frozenset({'m', 's', 'n', 'l', 'v', 'mi', 'ti', 'te', 'ne', 'ma', 'nu', 'ce', 'tu', 'sa', 'da',
                            'ca', 'va', 'le', 'li', 'de', 'si'})
SPLIT_REST = re.compile(r'(e|i|a|o|ai|am|ar|au|as|aș|ati|ați|ii|mi|ti|ți|l|n[^aeiouăâî\W\d]\w*)\b')
# A hashtag sent with a title ("IOSUA | #muzicacrestina").
HASHTAG = re.compile(r'\s*#[^\W\d_][\w-]*')
# "(cu Roxana Rus, Emanuel Coman)": who sings with, Romanian for "feat."; "(cu text)", "(cu versuri)".
WITH_CREDIT = re.compile(r"\s*\(\s*(cu\s+([A-ZĂÂÎȘȚ][\w'.-]+\s+[A-ZĂÂÎȘȚ][^)]*|text|versuri|intro)|"
                         r"(feat|ft|featuring)\b\.?[^)]*|(19|20)\d{2})\s*\)\s*$", re.IGNORECASE)
# "I Call Him Lord ft. Jonathan Zagrean": who sings with, at a title's end without brackets.
TRAILING_FEATURING = re.compile(r'\s+(feat|ft|featuring)\.?\s+\S.*$', re.IGNORECASE)
# What an upload's description adds: "..., audio postat de mesagerul.ro".
POSTED_BY = re.compile(r'[\s.,;-]*\b(audio|video|clip)\s+postat\s+de\b.*$', re.IGNORECASE)
# A Romanian hyphen sent with spaces ("El ne - a iubit", "Pregateste - te"): the word goes on after it.
# "a", "o" and the like join only a short word ("S - a", "Într - o", "ne - a"): after a long one they are words
# of their own ("Cunoasterea lui Dumnezeu - o prioritate").
SPACED_HYPHEN = re.compile(r'(\b[^\W\d_]{1,5} [-–] (?=(a|o|ai|am|ar|au|as|aș|ati|ați|aceea|acum)\b))|'
                           r'(\b(?i:intr|într|dintr|printr|pe|de) [-–] (?=(un|una)\b))|'
                           r'(\b(?i:mi|ti|ți|ni|vi|li|i) [-–] (?=e\b))|'
                           r'(\b[sș] [-–] (?=[^\W\d_]{2}))|'      # "s - acopăr" as "s-acopăr"
                           r'(\b(?i:cu) [-–] (?=[aă]\w))|'        # "cu - adevarat" as "cu-adevarat"
                           r'([^\W\d_] [-–] (?=(i|l|n|ii|mi|ti|ți|te|ma|mă|ne|va|vă|se|si|și|le|L|I)\b|n[^aeiouăâî\W\d]))')
# A title that names its artist in brackets at its end: "What Child Is This (Barlowgirl )".
TRAILING_NAME = re.compile(r'^(?P<title>.+?)\s*\(\s*(?P<name>[^()]{3,40}?)\s*\)$')
# A genre tagged at a title's end ("Într-o iesle ne-nsemnata | Colind"); "- Instrumental" is the recording's.
GENRE_TAG = re.compile(r'\s*[-–|]\s*(colinde?|christmas|worship|craciun)\s*$|^(colinde?|christmas|worship)\s*[-–|:]\s*(?=\w)',
                       re.IGNORECASE)
INSTRUMENTAL_TAG = re.compile(r'\s*[-–|]\s*instrumental\s*$', re.IGNORECASE)
# YouTube's "Artist - Topic" channels, sent as a title's part.
TOPIC = re.compile(r'^topic\s*[-–]\s*|\s*[-–]\s*topic$', re.IGNORECASE)
# A title that names no song: a CD's track ("Track 03"), a player's placeholder.
SPOT = re.compile(r'(^|[\W\d_])(jingle|promo|spot|reclama|publicitate|topic|semnal)([\W\d_]|$)')
PLACEHOLDER_TITLE = re.compile(r'((audio)?\s*track(\s*no\.?)?|pista|piesa|melodia|melodie|audio|titlu|untitled( project)?|'
                               r'unknown album(\s*\([^)]*\)?)?|unknown|'     # "Unknown Album (12/2/2007 12:12": a player's
                               r'necunoscut|muzica( crestina)?|cantari( crestine)?)(\s*[-–]?\s*\d*)', re.IGNORECASE)
ALBUM_ONLY = re.compile(r'^(cd|disc|vol(ume)?)\.?\s*\d+$', re.IGNORECASE)
# "Violeta vol.2 - Sunt mantuit": the album, then the song.
ALBUM_THEN_TITLE = re.compile(r'^.+?\b(vol(ume)?\.?\s*\d*|cd\s*\d+)\s*[-–|]\s*(?P<title>.+)$', re.IGNORECASE)
# "Cantari Vechi Speranta vol.02 Canta floare minunata": an album named before the song, no separator.
ALBUM_BEFORE_TITLE = re.compile(r'^.+?\bvol(ume)?\.?\s*\d+\s+(?P<title>[A-ZĂÂÎȘȚ].+)$', re.IGNORECASE)
# A group's name sent as the title, the song as the artist ("Tu vorbesti cu inima mea" | "GRUP ELAH").
GROUP_FIRST = re.compile(r'^(grup(ul)?|formatia|trupa)\b', re.IGNORECASE)
# An ensemble named by what it is: "Choir of King's College", "Corul de copii", "Orchestra Simfonica".
ENSEMBLE_FIRST = re.compile(r'^(the )?(choir|chorus|chorale|orchestra|ensemble|quartet|corul|fanfara)\b')     # not "Cor de ingeri canta"
ALBUM_MARKS = re.compile(r'\s*[-–,(]?\s*\b(vol(ume)?\.?\s*\d+|nr\.?\s*\d+|cd\s*\d+)\b.*$', re.IGNORECASE)
# Words about the file, not the song: "Official Video", "(2006 Remaster)", "- Remastered 1998", "(128 kbps)".
NOISE = re.compile(r'\s*[-–]?\s*[(\[|]?\s*\b(official\s+(music\s+|lyric\s+)?(video|audio)|lyric\s+video|lyrics?|'
                   r'videoclip(\s+oficial)?|audio\s+oficial|((19|20)\d{2}\s+)?(digitally\s+)?remaster(ed)?(\s+(19|20)\d{2})?|'
                   r'(\d{2,3}\s*)?kbps|(?<=[(\[])official(?=\s*[)\]]))\b\s*[)\]]?', re.IGNORECASE)     # "(Official)"
# "A - B", "A – B", "A | B", "A- B", "A -B": a separator a title rarely holds otherwise.
SEPARATOR = re.compile(r'\s+[-–|]\s+|\s*\|\s*|(?<=\w)[-–]\s+|\s+[-–](?=\w)')
# "Coca Saroni-Ești ...": no spaces, so only between a name (two to five capitalized words) and a
# capitalized title; Romanian hyphens ("m-a", "Ne-om", "într-o") are followed by small letters.
NAME = r"(?:[A-ZĂÂÎȘȚŞŢ][\w'.]*|și|si|&|and)"
GLUED = re.compile(rf'^({NAME}(?:\s+{NAME}){{1,4}})-(?=[A-ZĂÂÎȘȚŞŢ])(.+)$')
# A track number, a date or a time where the artist should be ("07", "081226", "12.00 003"); bands named
# by a number ("1907", "477") stay.
NOT_AN_ARTIST = re.compile(r'\d{1,2}|(?!477$)\d{3}|\d{5,}|[\d\s]*[.:][\d\s.:]*')     # "477" is a band; "085", "312" tracks
# An album's words ending an artist's name: "Speranta vol", "Excelsis Noul Album", "Harmony Band Official".
ARTIST_ALBUM_WORDS = re.compile(r'\s+(vol\.?|official|(noul |new )?album)$', re.IGNORECASE)     # "Bethel Music" is a name
YEAR = re.compile(r'(19|20)\d{2}')
# Bands named by a year: a year's rule would drop them before they could become known (song_variants.known_artist).
YEAR_BANDS = frozenset({'1907'})
JOINED_ARTIST = re.compile(r'^(&|și|si|and|feat\.?|ft\.?)\s', re.IGNORECASE)
NOT_A_NAME = {'', 'unknown', 'unknown artist', 'artist necunoscut', 'necunoscut', 'various', 'various artists'}
MAX_ARTIST_WORDS = 6


def _plain(text: str) -> str:
    decomposed = unicodedata.normalize('NFKD', text)
    return ' '.join(''.join(c for c in decomposed if not unicodedata.combining(c)).casefold()
                    .replace('&', ' si ').replace('+', ' si ').split())


def _undo_double_utf8(text: str) -> str:
    try:
        return text.encode('latin-1').decode('utf-8')
    except UnicodeError:
        try:
            return text.encode('cp1252').decode('utf-8')
        except UnicodeError:
            return text


# Written with a capital in a sentence-case title.
CAPITALIZED = frozenset({'domnul', 'domnului', 'doamne', 'dumnezeu', 'dumnezeule', 'dumnezeului', 'isus', 'isuse',
                         'isusului', 'hristos', 'cristos', 'mesia', 'mantuitorul', 'mântuitorul', 'emanuel', 'betleem',
                         'ierusalim', 'israel', 'romania', 'românia', 'craciun', 'crăciun', 'paste', 'paște', 'god',
                         'jesus', 'lord', 'christ', 'christmas'})


# The Name as we write it: "Isus", not "Iisus"; its endings stay (Iisuse → Isuse, IISUSULUI → ISUSULUI).
IISUS = re.compile(r'\b([Ii])[Ii](?=sus|SUS)')


def house_spelling(text: str) -> str:
    return IISUS.sub(r'\1', text or '')


def _sentence_case(text: str, min_words: int = 3) -> str:
    """A title in capitals ("VENITI SA NE INCHINAM") as a sentence; short ones may be names ("BBSO"), unless a
    known artist sings them (`min_words` 2: "PUTEREA DRAGOSTEI" by Betania Kids Choir)."""
    letters = [c for c in text if c.isalpha()]
    if len(text.split()) < min_words or not letters or any(c.islower() for c in letters):
        return text
    words = (text[0] + text[1:].lower()).split(' ')
    return ' '.join(w[:1].upper() + w[1:] if w.casefold().strip('.,!?;:') in CAPITALIZED else w for w in words)


def _decoded(text: str) -> str:
    """`text` read in the encoding it was written in, each letter whose bytes are lost as one of LOST."""
    text = MOJIBAKE_RE.sub(lambda m: MOJIBAKE[m.group(0)], _undo_double_utf8(html.unescape(text)))
    text = re.sub(r'\s\ufffd\s', ' – ', LOST_HAT_PIECE.sub(LOST_HAT, text))
    return re.sub(r'(?<=\w)\ufffd(?=s\b)', '’', text).replace('\ufffd', LOST_LETTER)


def repaired(text: str) -> str:
    """Text a station's server encoded wrong, put right (see the module's list)."""
    text = CONTROL_RE.sub(lambda m: CONTROL.get(m.group(0), ''), _lost_as_marks(_decoded(text)))
    return WEB_ADDRESS.sub(' ', text.translate(CEDILLA))


def lost_letters(title: Optional[str], artist: Optional[str]) -> int:
    """How many letters a server lost the two may still hold (a question's "?" counts too)."""
    return len(re.findall('[?\ufffd˘®Č]', f'{title or ""}{artist or ""}'))


def _lost_as_marks(text: str) -> str:
    return re.sub(f'[{LOST_COMMA}{LOST_HAT}{LOST_LETTER}]', '?', text)


# Romanian words with ă, â, î, ș or ț. The module needs only the standard library (tests/test_song_names.py), so its
# assets are found by its path: api/assets/.
ASSETS = Path(__file__).resolve().parents[4] / 'assets'
ROMANIAN_WORDS = ASSETS / 'romanian_words.txt'
WITHOUT_MARKS = str.maketrans('ăâîșț', 'aaist')
INNER_HAT = re.compile(r'(?<=\w)î(?=\w)')
WORD_WITH_LOST = re.compile(f'(?:[^\\W\\d_]|[{"".join(LOST)}])+')
NAME_LETTERS = 5     # a name's word this long is taken for the Romanian word it is
MAX_LOST_LETTERS = 5     # in one word: each is tried as four letters
# "?i" alone: "și" (Latin-1 has no ș or ț). Before or after a hyphen it may be "ți" ("?i-am", "aminte?te-?i").
LOST_SI = re.compile(f'(?<![\\w?’\'-])[?{LOST_COMMA}{LOST_LETTER}]([iI])(?![\\w?’\'-])')


@functools.cache
def _romanian_words() -> dict[str, list[str]]:
    """The words of ROMANIAN_WORDS by how they are written without marks."""
    found: dict[str, list[str]] = {}
    for line in ROMANIAN_WORDS.read_text(encoding='utf-8').splitlines():
        if line and not line.startswith('#'):
            found.setdefault(line.translate(WITHOUT_MARKS), []).append(line)
    return found


def _the_lost_letters(word: str, text_has: frozenset[str]) -> Optional[str]:
    """The letters `word` (in small letters) lost, in order, when every Romanian word it can be has the same ones
    there; else None. The other letters may be sent without their marks ("sfatuie?ti", "Împara?ia"), but not ones the
    text has elsewhere (`text_has`): its server sends those."""
    lost = [at for at, letter in enumerate(word) if letter in LOST]
    if len(lost) > MAX_LOST_LETTERS or len(lost) == len(word):
        return None

    def may_be(sent: str, letter: str) -> bool:
        if sent in LOST:
            return letter in LOST[sent]
        if sent in 'âî':
            return letter in 'âî'
        return sent == letter or (sent == letter.translate(WITHOUT_MARKS) and letter not in text_has)

    found = set()
    # "Dobînde?te": before 1993 an "î" inside a word, now written "â".
    spellings = {word.translate(WITHOUT_MARKS), INNER_HAT.sub('a', word).translate(WITHOUT_MARKS)}
    for spelling, letters in itertools.product(spellings, itertools.product('aist', repeat=len(lost))):
        plain = list(spelling)
        for at, letter in zip(lost, letters):
            plain[at] = letter
        for known in _romanian_words().get(''.join(plain), ()):
            if all(map(may_be, word, known)):
                found.add(''.join(known[at] for at in lost))
    return found.pop() if len(found) == 1 else None


def _lost_letters_back(text: str, is_name: bool = False) -> str:
    """`text` (as _decoded reads it) with each letter its station's server lost, in the words where only one can be
    it; the others as "?". Only the lost letters change, the rest stays as sent. A "?" after a word is a
    question's. In a name (`is_name`) a short word with a capital is left to the names we have ("Pi?a" is anyone's)."""
    text = text.translate(CEDILLA)
    if not any(mark in text for mark in LOST):
        return text
    text = LOST_SI.sub(lambda m: 'și' if m.group(1) == 'i' and m.string[:m.start()].strip() else 'Și', text)
    text_has = frozenset('ăâî') if re.search('[ăĂ]', text) else frozenset('âî' if re.search('[âîÂÎ]', text) else '')

    def word_back(match: re.Match) -> str:
        word = match.group().rstrip('?')
        if not any(mark in word for mark in LOST) or (back := _the_lost_letters(word.lower(), text_has)) is None:
            return match.group()
        if is_name and len(word) < NAME_LETTERS and not word.islower():
            return match.group()
        letters = [c for c in word if c not in LOST]
        in_capitals = len(letters) > 1 and all(c.isupper() for c in letters)
        first = not re.search(r'\w', text[:match.start()])
        restored = iter(back)
        word = ''.join((next(restored).upper() if in_capitals or (first and not at) else next(restored))
                       if letter in LOST else letter for at, letter in enumerate(word))
        return word + '?' * (len(match.group()) - len(word))

    return _lost_as_marks(WORD_WITH_LOST.sub(word_back, text))


def spaced(text: str) -> str:
    """No space before a comma and one after it (not inside "10,000"), spaces around "&", none inside
    brackets. A "?" before a letter is one a word lost ("pentru ?ara"): it keeps its space."""
    text = re.sub(r'\s+([,;!]|\?(?![^\W\d_]))', r'\1', text)
    text = re.sub(r'([,;])(?!\s|\d)|(?<=\D)([,;])(?=\d)', lambda m: f'{m.group(1) or m.group(2)} ', text)
    text = re.sub(r'\s*&\s*', ' & ', text)
    text = re.sub(r'([(\[])\s+', r'\1', re.sub(r'\s+([)\]])', r'\1', text))
    return ' '.join(text.split()).strip(' ,;')


def _tidy_text(text: Optional[str]) -> str:
    text = repaired(str(text or '')).strip()
    text = spaced(' '.join(text.replace(' _ ', ' - ').replace('_', ' ').split()))
    text = DURATION.sub('', LEADING_CLOCK.sub('', text))
    text = POSTED_BY.sub('', re.sub(r'\s*\(\s*\)', '', text))
    text = TRACK_NUMBER.sub('', NOISE.sub(' ', HASHTAG.sub(' ', WITH_CREDIT.sub('', TOPIC.sub('', text)))))
    return ' '.join(text.split()).strip(' -–|')


def _artist_or_none(text: str, is_artist: Callable[[str], bool]) -> Optional[str]:
    text = ALBUM_MARKS.sub('', text).strip(' -–|,')
    if (album_words := ARTIST_ALBUM_WORDS.search(text)) and len(text[:album_words.start()]) > 3:
        text = text[:album_words.start()].strip(' -–|,')     # "TB Music" stays
    if not re.search(r'[^\W_]', text):
        return None     # "/"
    if (not text or _plain(text) in NOT_A_NAME or ALBUM_ONLY.fullmatch(text) or NOT_AN_ARTIST.fullmatch(text)
            or not_an_artist(text)):
        return None
    # A year ("2024 - Promo RadioSOS"), unless it is a band's name ("1907").
    return None if YEAR.fullmatch(text) and text not in YEAR_BANDS and not is_artist(text) else text


def _sung_psalm(plain_title: str, artist: str, is_artist: Callable[[str], bool]) -> bool:
    """Whether a psalm is sung: a known artist's ("Frații Groza" | "Psalmul 103"), or a name's that is no reader's
    ("Continental Kids" | "Psalmul 8"); a reading names a verse, a translation or its reader."""
    if not (PSALM.search(plain_title) and artist):
        return False
    if is_artist(artist):
        return True
    plain_artist = _folded(artist)
    return bool(_artist_or_none(_tidy_text(artist), is_artist)) and not (
        PSALM_READER.search(plain_artist) or TALK_ARTIST.search(plain_artist) or PSALM_VERSE.search(plain_title))


def _a_bracketed_name(text: str) -> bool:
    """Whether brackets ending a title hold a person's name ("Alvis Barnett"), not a version ("Radio Edit")."""
    return (2 <= len(text.split()) <= 3 and _names_only(text) and not re.search(r'\d', text)
            and not VERSION_WORDS.search(_folded(text)) and not set(_folded(text).split()) & NOT_IN_NAMES)


def _known_artist_in_brackets(title: str, is_artist: Callable[[str], bool]) -> Optional[tuple[str, str]]:
    """(artist, title) when a title sent without its artist names a known artist in brackets at its end ("What
    Child Is This (Barlowgirl)")."""
    if (bracketed := TRAILING_NAME.match(title)) and is_artist(bracketed.group('name')):
        return bracketed.group('name'), _tidy_text(bracketed.group('title'))
    return None


def _split(title: str) -> Optional[tuple[str, str]]:
    """(artist, title) from "artist - title" with any separator, or None."""
    parts = SEPARATOR.split(title, maxsplit=1)
    if len(parts) == 2 and parts[0].strip() and parts[1].strip():
        return parts[0].strip(), parts[1].strip()
    if (letter := LETTER_SEPARATOR.search(title)) and GROUP_FIRST.match(_folded(title[:letter.start()])):
        return title[:letter.start()].strip(), title[letter.end():].strip()     # "Grup barbatesc Fratii Prisacariu I Cum sa nu-L..." 
    glued = GLUED.match(title)
    return (glued.group(1), glued.group(2)) if glued else None


def _filler(text: str) -> bool:
    """Whether a piece before a title names nothing: a number, year, time or date ("2024", "09.12.2026"), a
    placeholder ("Unknown Artist", "Track 5") or a station's spot ("2026.JINGLE SUNO")."""
    plain = _plain(text)
    return (not re.search(r'[^\W\d_]{2}', DATE_TEXT.sub('', text)) or plain in NOT_A_NAME
            or bool(PLACEHOLDER_TITLE.fullmatch(text.strip())) or bool(SPOT.search(_folded(text))))


def _without_dates(title: str) -> str:
    """The title without a part that is only a date ("... Ep.343 - 09 decembrie 2026"), when more is left."""
    title = DATED_IN_BRACKETS.sub('', title).strip() or title       # "Ce frumoase îți sunt picioarele (9 dec.)"
    parts = [part.strip() for part in SEPARATOR.split(title)]
    kept = [part for part in parts if not DATE_TEXT.fullmatch(part)]
    return ' - '.join(kept) if kept and len(kept) < len(parts) else title


def programme_title(title: str) -> str:
    """A programme's title without its episode and date, so each airing is one song ("Cuvântul lui Dumnezeu
    pentru astăzi Ep.343" is "Cuvântul lui Dumnezeu pentru astăzi")."""
    plain = EPISODE.sub('', DATE_TEXT.sub('', title))
    plain = ' '.join(plain.split()).strip(' -–|,.')
    return plain[:1].upper() + plain[1:] if plain else title


def _without(text: str, other: str) -> str:
    """`text` without `other` repeated in it after a separator: the artist in the title ("Puiu Chibici &
    Grupul Mesia - Israel"), or the title in the artist ("FBCP Worship – Joy To the World")."""
    parts = [part.strip() for part in re.split(rf'{SEPARATOR.pattern}|\s+/\s+', text)]
    kept = [part for part in parts if _plain(part) != _plain(other)]
    return ' - '.join(kept) if kept and len(kept) < len(parts) else text


# Letters a station typed for "ă": "ä" outside German ("DE CINE SÄ MÄ TEM"), and "ă" with a tone mark ("rắsare").
# "Ä" before a stray byte is double-encoded UTF-8's ("PersonalitÄ\x83i"): song_text repairs it.
BREVE_STANDIN = re.compile(r'[äÄ](?![\x80-\xbf?])')
TONED_BREVES = str.maketrans({'ắ': 'ă', 'ằ': 'ă', 'ẳ': 'ă', 'ẵ': 'ă', 'ặ': 'ă',
                              'Ắ': 'Ă', 'Ằ': 'Ă', 'Ẳ': 'Ă', 'Ẵ': 'Ă', 'Ặ': 'Ă'})
GERMAN = re.compile(r'[öüßÖÜ]|\b(und|der|die|das|ich|ist|für|nacht|bist|gott|herr|lied)\b', re.IGNORECASE)
# A word's lowercase piece after its hyphen: "Du-mă", "Mi-ai", "VI-lea". Sent alone at a title's start it is
# the rest of a title a station split at that hyphen; inside a name it is no name's ("Schimbă-mi inima").
CLITICS = ('mi|ti|ți|ma|mă|ne|va|vă|se|te|le|ai|am|ar|au|i|l|n|e|lea')
HYPHEN_PIECE = re.compile(rf'^({CLITICS})(?=\s|$)')
CLITIC_HYPHEN = re.compile(rf'[^\W\d_]-(?i:{CLITICS}|o|a|e|om)\b')     # "sa-L", "m-I": God's, in capitals
ROMAN = re.compile(r'\b[IVXLC]+$')
# A word's piece before its hyphen, ending what a station sent as the artist: "Domnul ne" | "a chemat".
ARTIST_ENDING_PIECES = frozenset({'ne', 'mi', 'ti', 'ți', 'te', 'se', 'le', 'ni', 'vi', 'si', 'și'})
# An album's name and a piece of the title before the hyphen: "Simina vol.3 -Mi" | "ai dat harul".
ARTIST_THEN_PIECE = re.compile(r'^(?P<artist>.+?)\s+-\s?(?P<piece>[^\W\d_]{1,3})$')
# A title sent as a file's name: "esti-necuprins-in-bunatate-master".
FILE_SUFFIX = re.compile(r'\s+(master|mastered|final|mix|v\d+)$', re.IGNORECASE)
# A genre sent as the title, the song as the artist: "O stea răsare în depărtare" | "colind nou".
GENRE_TITLE = re.compile(r'^(colinde?|colind nou|cantare|cantec|imn|worship)$')
# A name leading a title, before " - ": two to four capitalized words ("Beni Buble - Cântări Vechi").
NAME_THEN_REST = re.compile(r'^(?P<name>[A-ZĂÂÎȘȚ][^\W\d_]+(?: (?:si|și|&) )?(?: [A-ZĂÂÎȘȚ][^\W\d_]+){1,3}) - .+$')
# A comma with no space after it: before a word, or between a verse's numbers ("4:6,7"); not a number's
# ("10,000", "101,7 FM").
COMMA_GLUED = re.compile(r',(?=[^\s\d])|(?<=:\d),(?=\d)|(?<=:\d\d),(?=\d)|(?<=:\d\d\d),(?=\d)')
# Quotes around a whole title: “Ce frumoase îți sunt picioarele”.
QUOTED = re.compile(r'[“”„"«»]\s*(?P<inner>[^“”„"«»]+?)\s*[“”„"«»]')
SMALL_WORDS = frozenset({'si', 'și', 'de', 'din', 'cu', 'la', 'in', 'în', 'and', 'of', 'the', '&'})


def _romanian_letters(title: str, artist: str) -> tuple[str, str]:
    """`title` and `artist` with the letters stations type for "ă" as "ă", unless they are German."""
    # NFC first: a station may send "ä" as "a" and a combining diaeresis ("muräsan").
    title = unicodedata.normalize('NFC', title).translate(TONED_BREVES)
    artist = unicodedata.normalize('NFC', artist).translate(TONED_BREVES)
    if GERMAN.search(f'{title} {artist}'):
        return title, artist
    return BREVE_STANDIN.sub(_breve, title), BREVE_STANDIN.sub(_breve, artist)


def _breve(letter: re.Match) -> str:
    """"ă" in a word in small letters ("NÄscut", "mä"), "Ă" in capitals ("MÄNA")."""
    before = letter.string[letter.start() - 1:letter.start()]
    return 'ă' if letter.group() == 'ä' or before.islower() else 'Ă'


def _rejoined(title: str, artist: str, is_artist: Callable[[str], bool]) -> tuple[str, str]:
    """(title, artist) of a title a station split at a hyphen, put back together: "Du" | "ma pe stanca Ta" as
    "Du-ma pe stanca Ta", "Simina vol.3 -Mi" | "ai dat harul" as "Mi-ai dat harul" by "Simina vol.3",
    "Papa Paul al VI" | "lea - Intalnirea" as "Intalnirea" by "Papa Paul al VI-lea"."""
    if artist and _folded(artist).endswith(f'-{_folded(title)}'):
        return artist, ''       # "Nu te pierde-n deznadejde" | "n deznadejde": the whole title, then its piece
    if artist and re.match(r'[LIlin](?= )', title) and re.search(r'(^|\s)[^\W\d_A-ZĂÂÎȘȚ]{1,4}$', artist):
        return f'{artist}-{title}', ''      # "Haideti sa" | "L Laudam", a station's "sa - L" for "să-L"
    last = artist.split()[-1] if artist else ''
    if (artist and len(artist.split()) > 1 and (len(last) == 1 or last in ARTIST_ENDING_PIECES)
            and re.match(r'[^\W\d_A-Z]{1,3}\b', title)):
        return f'{artist}-{title}', ''      # "Un Rege S" | "a Nascut", a station's "S - a" for "S-a"
    if not artist or not (piece := HYPHEN_PIECE.match(title)):
        return title, artist
    if piece.group(1) == 'lea' and ROMAN.search(artist):
        return title[3:].strip(' -–'), f'{artist}-lea'
    if piece.group(1) == 'lea':
        return title, artist
    if album := ARTIST_THEN_PIECE.match(artist):
        return f"{album.group('piece')}-{title}", album.group('artist')
    # One word ("Du", "Schimba"), or words in small letters after a capital ("Nu ai motive sa"); a name sent all
    # in small letters ("elvis din barbulesti") is a name.
    no_name = len(artist.split()) == 1 or (artist != artist.lower() and any(
        word[:1].islower() and word not in SMALL_WORDS for word in artist.split()[1:]))
    if no_name and not is_artist(artist) and not GROUP_FIRST.match(_folded(artist)):
        return f'{artist}-{title}', ''
    return title, artist


def _unhyphened(title: str) -> str:
    """A title sent as a file's name with spaces again: "esti-necuprins-in-bunatate-master" as "esti necuprins in
    bunatate"; a word's own hyphen stays ("Nu-i"), and so does a name spelled out ("J-E-S-U-S")."""
    pieces = title.split('-')
    # Two words of four letters or more: not a word spelled out ("J-E-S-U-S", "A-scul-ta-rea").
    if ' ' in title or '_' in title or len(pieces) < 4 or sum(len(piece) >= 4 for piece in pieces) < 2:
        return title
    text = pieces[0]
    for piece in pieces[1:]:
        text += ('-' if HYPHEN_PIECE.fullmatch(piece.lower()) else ' ') + piece
    return FILE_SUFFIX.sub('', text)


def name_case(name: str) -> str:
    """A name sent all in small letters or all in capitals with a name's capitals: "aurica murasan" and "AURICA
    MURASAN" as "Aurica Murasan". An acronym stays: a single word of five letters or fewer ("BBSO", "ELIM"), a
    short word without vowels ("TB Music") or one with dots ("B.B.S.O.")."""
    words = (name or '').split()
    if not words or (name != name.lower() and name != name.upper()):
        return name[:1].upper() + name[1:]     # "rromii din Bacesti" as "Rromii din Bacesti"
    if name == name.upper() and len(words) == 1 and len(name) <= 5:
        return name
    return ' '.join(_name_word(word, index, name == name.upper()) for index, word in enumerate(words))


def _name_word(word: str, index: int, in_capitals: bool) -> str:
    lower = word.lower()
    if index and lower in SMALL_WORDS:
        return lower
    if in_capitals and ('.' in word or (len(word) <= 3 and not re.search(r'[aeiouyăâî]', lower))):
        return word     # an acronym: "B.B.S.O.", "TB", "DJ" ("UN", "PE", "LA" are words)
    return lower[:1].upper() + lower[1:]


# A video's title as a station sends it: "''Glorie LUI'' | Grupul Eldad | LIVE | Eldad Music".
# A recording's version named in brackets, not who sings it.
VERSION_WORDS = re.compile(r'\b(edit|version|versiune|mix|remix|live|acoustic|instrumental|demo|remaster\w*|cover|'
                           r'reprise|mono|stereo|single|album|original|extended|feat|ft|session|karaoke|playback)\b')
# An album's track with no title: "Christmas Hymns Track 01".
# Words a bracket ending a title holds when it names no one: "(Your Voice)", "(Isaia 59)".
NOT_IN_NAMES = frozenset('your my his our their the of in on to for an and with from you me we lord god jesus isus '
                         'domnul doamne hristos cristos psalm psalmul'.split())
ALBUM_TRACK = re.compile(r'(?<=\w)\s+track\s*\d+$', re.IGNORECASE)
ALBUM_WORDS = re.compile(r'\b(vol(um(e)?)?|hymns|songs|music|collection|album|instrumentals?|christmas)\b')
# "I" or "l" standing for "|" between a group's name and the title (rve-viena: "Grup ... I Cum sa nu-L cantam").
LETTER_SEPARATOR = re.compile(r'\s[Il]\s(?=[A-ZĂÂÎȘȚ])')
# Who wrote or arranged a classical piece, before its title: "Traditional / Arr. Davies: The Holly and the Ivy".
COMPOSER_BEFORE_TITLE = re.compile(r'^(traditional|trad\.?|anonymous|anon\.?)(\s*/\s*arr\.?[^:]{0,40})?\s*:\s*(?=\S)',
                                   re.IGNORECASE)
TRADITIONAL_FIRST = re.compile(r'^(traditional|trad\.?|anonymous|anon\.?)\s*,\s*(?=\S)', re.IGNORECASE)
# A series' part as radio-predic sends sermons: "Patriarhii - 07 _ Avram".
SERIES_EPISODE = re.compile(r'\s[-–]\s\d{1,3}\s_\s')
# A track's number before a word no count goes with ("7 În Ziua Ntâi", "12 How Deep...").
TRACK_BEFORE_WORD = re.compile(r'\d{1,2}\.?\s+(?=(in|în|cu|pe|la|din|ce|sa|să|cand|când|doamne|isus|eu|tu|el|ma|mă|'
                               r'te|iti|îți|imi|îmi|este|vino|azi|astazi|astăzi|acum|cat|cât|ca|că|nu|daca|dacă|of|the|'
                               r'how|when|what|you|my|i)\b)', re.IGNORECASE)
# What a station's software adds at a title's end: a "%", a file's extension.
TRAILING_MARKS = re.compile(r'(\s+%+|\s*\.(mp3|wma|m4a|wav|flac|ogg|aac)|(?<=[^\s(])\(\d\))+\s*$', re.IGNORECASE)
# A number in brackets after an artist's name: a music database's second of the name ("David Lela (2)", rve-viena).
NAME_NUMBER = re.compile(r'\s*\(\d{1,2}\)\s*$')
# A word spelled out letter by letter ("E M A N U E L"): one word.
SPACED_LETTERS = re.compile(r'(?:[^\W\d_] ){3,}[^\W\d_]')
# Romanian forms whose hyphen a station's software turned into a space (radio-gosen: "El S a născut", "Intr o
# cetate", "Nimeni n a adus", "Spune mi"): the hyphen back. "It s a" in English is "It's a".
LOST_HYPHEN = re.compile(r"(?<![\w'’-])(?P<word>[sSnN]) (?P<rest>a|ai|am|au|ar|aș|as|ați|ati)(?=[\s,.!?]|$)"
                         r"|(?<![\w'’-])(?P<into>[îiÎI]ntr|[dD]intr|[pP]rintr) (?P<one>o|un|una)(?=[\s,.!]|$)"
                         r"|(?<![\w'’-])(?P<me>[mMțȚtT]i) (?P<is>e)(?=[\s,.!]|$)"
                         r"|(?<![\w'’-])(?P<verb>[sS]pune|[dD]ă|[iI]art[aă]|[țȚ]ine|[îiÎI]nva[tț][aă]|[cC]heam[aă]|"
                         r"[aA]jut[aă]|[lL]as[aă]|[aA]du|[cC]ondu|[sS]cap[aă]|[pP][aă]ze[sș]te|[uU]mple|"
                         r"[cC]urăț[aă]|[sS]chimb[aă]|[tT]reze[sș]te|[rR]idic[aă]|[pP]rime[sș]te|"
                         r"[cC]ercet[eă]az[aă]|[mM][aâ]ntuie[sș]te) (?P<clitic>mi|m[aă]|ne|ți|ti|le)(?=[\s,.!]|$)")
ENGLISH_BEFORE_S = frozenset({'it', 'that', 'what', 'there', 'here', 'he', 'she', 'who', 'let', 'where', 'how'})


def _hyphens_back(title: str) -> str:
    """`title` with the hyphens of its Romanian forms, when a station sent them as spaces (LOST_HYPHEN)."""
    def joined(match: re.Match) -> str:
        if match['word']:
            before = title[:match.start()].split()[-1:]
            if match['word'] in 'sS' and before and _folded(before[0]) in ENGLISH_BEFORE_S:
                return f"'{match['word']} {match['rest']}"      # "It s a Bright Day": an apostrophe lost
            return f"{match['word']}-{match['rest']}"
        if match['into']:
            return f"{match['into']}-{match['one']}"
        if match['me']:
            return f"{match['me']}-{match['is']}"
        return f"{match['verb']}-{match['clitic']}"
    return re.sub(r" '(?=[sS] )", "'", LOST_HYPHEN.sub(joined, title))


# Each word a station's software sends without ă, ș and ț, and the word it is ("nscut născut").
LOST_LETTER_WORDS = ASSETS / 'lost_letter_words.txt'
LOSABLE_LETTER = re.compile('[ăĂșȘțȚşŞţŢ]')
# A word, not one beside a "?", a letter a server lost (song_variants._restored), nor one inside a number.
LETTERED_WORD = re.compile(r'(?<![\w?])[^\W\d_]+(?![\w?])')
# Words of one letter, once another word shows the title lost its letters ("S dm de veste": "Să dăm de veste").
LOST_ONE_LETTER_WORDS = {'i': 'și', 's': 'să', 'S': 'Să'}
# What follows a short word that is a form's piece ("S-a", "i-a") or an abbreviation's ("fr.Emanuel").
PIECE_AFTER = re.compile(r"[-'’.]")


@functools.cache
def _lost_letter_words() -> dict[str, str]:
    lines = LOST_LETTER_WORDS.read_text(encoding='utf-8').splitlines()
    return dict(line.split(' ', 1) for line in lines if line and not line.startswith('#'))


def _cased_as(sent: str, word: str) -> str:
    if len(sent) > 1 and sent.isupper():
        return word.upper()
    return word[:1].upper() + word[1:] if sent[:1].isupper() else word


def _letters_back(title: str) -> str:
    """`title` with the ă, ș and ț a station's software left out, in each word that is no word without them ("Vin
    Srbtorile De Crciun" is "Vin Sărbătorile De Crăciun"); "i" as "și" and "s" as "să" once another word shows the
    title lost them ("S dm de veste"). No word of two letters in capitals ("RU"), nor of one or two beside a hyphen,
    an apostrophe or a period ("S-a", "It's", "fr.Emanuel"). A title with any of these letters had them to send."""
    if LOSABLE_LETTER.search(title):
        return title
    known = _lost_letter_words()

    def a_piece(match: re.Match) -> bool:
        text = match.string
        before, after = text[max(match.start() - 1, 0):match.start()], text[match.end():match.end() + 1]
        return len(match.group()) <= 2 and bool(PIECE_AFTER.match(before) or PIECE_AFTER.match(after))

    def word_back(match: re.Match) -> str:
        word = match.group()
        if len(word) < 2 or (len(word) == 2 and word.isupper()) or a_piece(match):
            return word
        return _cased_as(word, found) if (found := known.get(word.lower())) else word

    def one_letter_back(match: re.Match) -> str:
        return match.group() if a_piece(match) else LOST_ONE_LETTER_WORDS.get(match.group(), match.group())

    restored = LETTERED_WORD.sub(word_back, title)
    return LETTERED_WORD.sub(one_letter_back, restored) if restored != title else title


# A church's or station's live broadcast, named alone: "Betel Alcala LIVE".
LIVE_BROADCAST = re.compile(r'(?P<name>[^-–|]+?)\s+live!?', re.IGNORECASE)     # "BBSO - Psalmul Live" is a song
# An album's volume, its name and the track's number before the title ("Vol. 6 - Bucuria Craciunului - 09 - ...").
VOLUME_ALBUM_TRACK = re.compile(r'^(vol(ume)?|cd)\.?\s*\d+\s*[-–]\s*[^-–]+?\s*[-–]\s*\d{1,3}\s*[-–.]\s*(?P<title>\S.*)$',
                                re.IGNORECASE)
# A track's number and its song, sent as the artist beside a placeholder title ("01. de vrei, iubite" | "Track 01").
NUMBERED_SONG = re.compile(r'^\d{1,3}\s*[.)-]?\s+(?P<song>[^\W\d_].{2,})$')
# What is left of a title that only named the file's format ("Mp3 @192 kbps", "MP# at 192kbps") without its bitrate.
FILE_FORMAT_TITLE = re.compile(r'(mp3?|mp#|wma|m4a)(\s*(@|at))?', re.IGNORECASE)
# A release's "new" with its year after a title ("Sus strajere ! NOU 2024", "Rasună cerul | Familia Petrean ~ Nou 2025").
NEW_RELEASE_TAG = re.compile(r'\s*[~|\-–]?\s*\(?\b(nou|noua|new)!*\s+(19|20)\d{2}\)?\s*$', re.IGNORECASE)
# A station's own name sent as the artist of its own items ("9Fm" | "Joy to the World - Casting Crowns - Casting Crowns").
STATION_AS_ARTIST = re.compile(r'\d{1,3}\s*fm')
PLACEHOLDER_ARTIST = re.compile(r'(various|unknown|diversi)(\s+artists?)?|artist(i)?\s+(necunoscut|diversi)',
                                re.IGNORECASE)
PLACEHOLDER_BEFORE = re.compile(r'^(unknown artist|various artists?)\s*[-–]\s*', re.IGNORECASE)
PIPED_NOISE = re.compile(r'(live|official( music)?( video| audio)?|(lyric|music) video|lyrics?|audio|video|hd|4k|'
                         r'videoclip|cover)', re.IGNORECASE)
# "Bethesda Choir - Night of Carols 2024": a choir's name, then a concert's.
NAME_THEN_DATED_ALBUM = re.compile(r'(?P<name>[^-–|\d]+?)\s+[-–]\s+(?P<album>.*\b(19|20)\d{2}\b.*)')


def _piped(text: str) -> Optional[tuple[str, str]]:
    """The title and the artist of a video's title, its parts split by " | ": the first two that are not
    "LIVE", "Official Video", "COLIND"; its first part alone when that names the artist too ("UniSong – Domn al
    Domnilor | Cântare de laudă"); None when `text` is no such title."""
    if (text or '').count(' | ') < 2:
        return None
    parts = [PLACEHOLDER_BEFORE.sub('', part.strip(" '\"“”„")) for part in text.split(' | ')]
    parts = [part for part in parts if part and not PIPED_NOISE.fullmatch(part) and not GENRE_TITLE.fullmatch(_folded(part))]
    if parts and (dash := re.search(r'\s[-–]\s?', parts[0])):
        first, rest = parts[0][:dash.start()], parts[0][dash.end():]
        if len(first.split()) == 1 and len(parts) >= 2 and _names_only(parts[1]):
            return rest, parts[1]     # "Aprinde - Aprinde-ma ISUSE | Grupul Eldad | LIVE": a word of the title first
        return parts[0], ''
    return (parts[0], parts[1]) if len(parts) >= 2 else None


def _first_part(text: str) -> str:
    """A video's title's first part that is not "LIVE", "Official Video" or a genre."""
    parts = [part.strip(" '\"“”„") for part in text.split(' | ')]
    return next((part for part in parts if part and not PIPED_NOISE.fullmatch(part)
                 and not GENRE_TITLE.fullmatch(_folded(part))), text)


def _names_or_nothing(text: str) -> bool:
    """Whether `text` is a channel's name ("Misiunea Eldad"), a clock or empty: no title beside a video's."""
    return not re.search(r'[^\W\d_]{2}', text or '') or _names_only(text)


def _album_artist(album: str, is_artist: Callable[[str], bool]) -> str:
    """The known artist an album's name ends with ("Cantari Vechi Speranta vol.02": "Speranta"); '' if none."""
    words = ALBUM_MARKS.sub('', album).split()
    return next((' '.join(words[-count:]) for count in range(1, min(4, len(words)) + 1)
                 if is_artist(' '.join(words[-count:]))), '')


def _unquoted(text: str) -> str:
    """`text` without the quotes around all of it."""
    return quoted.group('inner') if (quoted := QUOTED.fullmatch(text)) else text


def _names_only(text: str) -> bool:
    """Whether `text` is only names ("Kate, Tessa & Emma Repede", "Sofia, Alin si Emima Timofte & TB Music"):
    capitalized words, and "si", "&", "feat" between them; "o zi, vine-o zi" is a title."""
    words = re.findall(r'[^\W\d_]+', text)
    return bool(words) and all(word[:1].isupper() or word.lower() in SMALL_WORDS | FEATURING for word in words)


def _a_sentence(text: str) -> bool:
    """Whether `text` reads as a title's words: a comma, or two small words of three letters or more ("for KING &
    COUNTRY" is a band's name)."""
    words = re.findall(r'[^\W\d_]+', text)
    return bool(words) and not not_an_artist(text) and not _names_only(text) and (',' in text or sum(
        1 for word in words if word.islower() and len(word) >= 3 and word not in SMALL_WORDS) >= 2)


def _a_name(text: str) -> bool:
    """Whether `text` is a name: two to four capitalized words ("Oana Fisca"), "si" or "&" between them."""
    words = text.split()
    return (2 <= len([w for w in words if w.lower() not in SMALL_WORDS]) <= 4 and _names_only(text)
            and not re.search(r'[\d,]', text))


HOLY_NAMES = CAPITALIZED - {'emanuel', 'israel'}     # which people and groups are named too


def reads_as_swapped(title: str, artist: str) -> bool:
    """Whether the title reads as a name and the artist as a title, not a group's ("Anelise Copil" | "Nu va temeți");
    only a hint: song_variants._right_way_round looks at the songs of both."""
    return (_a_name(title) and not HOLY_NAMES & set(title.casefold().split()) and not _names_only(artist)
            and not GROUP_FIRST.match(_folded(artist)) and not ENSEMBLE_FIRST.match(_folded(artist)))


def _a_phrase(text: str) -> bool:
    """Whether `text` reads as a title, not a name: capitalized, with two or more small words of three letters."""
    words = text.split()
    return words[:1] != [] and words[0][:1].isupper() and sum(
        1 for word in words[1:] if word[:1].islower() and len(word) >= 3 and word not in SMALL_WORDS) >= 2


def tidy(title: Optional[str], artist: Optional[str],
         is_artist: Callable[[str], bool] = lambda name: False) -> tuple[Optional[str], Optional[str]]:
    """(title, artist) put right; title None when nothing in it is a song's title.
    `is_artist(name)`: whether `name` is a known artist's (song_variants.known_artist): one that many songs
    name as their artist and few as their title, so a station that swaps the two does not make one."""
    title, artist = _decoded(' '.join(str(title or '').split())), _decoded(' '.join(str(artist or '').split()))
    title, artist = _lost_letters_back(title), _lost_letters_back(artist, is_name=True)
    if (artist or '').count('(') > (artist or '').count(')') and (title or '').count(')') > (title or '').count('('):
        title, artist = f'{artist}-{title}', ''      # "DZPC - 079 (ASCULTA SI ADU" | "TI AMINTE)": split inside its brackets
    title, artist = _unquoted(title), _unquoted(artist)       # “Ce frumoase îți sunt picioarele (9 dec.)”
    if title and (track := VOLUME_ALBUM_TRACK.match(title)):
        title = track['title']      # "Vol. 6 - Bucuria Craciunului - 09 - Sarbatoritul nu e-n iesle" by Ruben Filoti
    if title and PLACEHOLDER_TITLE.fullmatch(title) and (numbered := NUMBERED_SONG.match(artist or '')):
        named = house_spelling(_sentence_case(numbered['song'], 2))
        return named[:1].upper() + named[1:], None      # "Track 01" | "01. de vrei, iubite": the song sent as the artist
    if len((untagged := NEW_RELEASE_TAG.sub('', title)).split()) >= 2:
        title = untagged        # "Sus strajere ! NOU 2024", "... ~ Nou 2025": a release's tag; "Colind nou 2017" stays
    if ' ~ ' in title and (not artist or PLACEHOLDER_ARTIST.fullmatch(artist)):
        title = title.replace(' ~ ', ' - ')      # "Voia Ta ~ Carmen Prodan": a title and who sings it, as with " - "
    title, artist = COMPOSER_BEFORE_TITLE.sub('', title), TRADITIONAL_FIRST.sub('', artist)
    # "Traditional, Choir of King's College" | "Traditional / Arr. Davies: The Holly and the Ivy"
    title, artist = _romanian_letters(_unhyphened(title), artist)
    title, artist = _rejoined(title, artist, is_artist)
    if STATION_AS_ARTIST.fullmatch(_folded(artist)) and len(parts := title.split(' - ')) >= 3 and is_artist(parts[-1]):
        # "9Fm" | "Gloria - Angels We Have Heard on High - BYU": title, album, artist; a medley keeps what it sings
        title = ' - '.join(parts[:-1]) if _folded(parts[0]).strip() in ('medley', 'colaj') else parts[0]
        artist = parts[-1]
    if title and _folded(title).strip() == _folded(ALBUM_MARKS.sub('', artist)).strip() and (
            is_artist(title) or ALBUM_MARKS.search(artist)):
        return None, None     # "Saron" | "Saron", "Paradis" | "Paradis vol.03": no song named; "Asa cum sunt" twice is a title
    if piped := (_names_or_nothing(title) and _piped(artist)) or (_names_or_nothing(artist) and _piped(title)):
        title, artist = piped       # "Misiunea Eldad" | "''Glorie LUI'' | Grupul Eldad | LIVE | Eldad Music"
    if GENRE_TITLE.fullmatch(_folded(title)) and _a_phrase(artist):
        title, artist = artist, ''
    elif (swapped := NAME_THEN_REST.match(title)) and _a_phrase(artist) and not GROUP_FIRST.match(_folded(artist)):
        title, artist = artist, swapped.group('name')     # "Un drum, o cale" | "Beni Buble - Cântări Vechi"
    elif (_a_sentence(artist) and _a_name(title) and not GROUP_FIRST.match(_folded(artist))
          and not ENSEMBLE_FIRST.match(_folded(artist))):      # "Choir of King's College" | "The Holly and the Ivy"
        title, artist = artist, title       # "Iti multumesc, Isus" | "Oana Fisca": sent the other way around
    elif ((concert := NAME_THEN_DATED_ALBUM.fullmatch(title)) and _names_only(concert.group('name'))
          and re.search(r'[^\W\d_]{3}', concert.group('album')) and re.search(r'[^\W\d_]{3}', artist)
          and not _names_only(artist) and not is_artist(artist)     # "DOR DE IZVOR - 27.09.2026" is a date
          and _folded(artist) not in _folded(concert.group('name'))):     # "NOU!!! Fratii Lihoni - Zi de zi... 2019"
        title, artist = artist, concert.group('name')     # "Ce minune Mare!" | "Bethesda Choir - Night of Carols 2024"
    if _folded(artist) in HYPHENED_WORDS and SPLIT_REST.match(title):
        # The title a station split at its hyphen ("Mi" | "e dor" for "Mi-e dor"): one title again.
        title, artist = f'{artist}-{title}', ''
    if CLOCK.fullmatch(artist):
        artist = ''
    if artist and (album := ALBUM_THEN_TITLE.match(title)):
        title = album.group('title')
    elif not artist and (album := ALBUM_BEFORE_TITLE.match(title)):
        title, artist = album.group('title'), _album_artist(title[:album.start('title')], is_artist)
    elif (artist and GROUP_FIRST.match(_folded(title)) and not GROUP_FIRST.match(_folded(artist))
          and not re.search(r'\b(feat|ft)\b', _folded(artist))):
        title, artist = artist, title
    elif ALBUM_MARKS.search(title) and artist and not ALBUM_MARKS.search(artist):
        title, artist = artist, title
    if ' | ' in artist:
        artist = _first_part(artist)     # "Grup Elah | COLIND | Official Video"
    if artist and (numbered := TRACK_BEFORE_WORD.match(title)):
        title = title[numbered.end():]     # "7 În Ziua Ntâi A Săptămânii": no count is followed by "În"
    if (artist and (NOT_AN_ARTIST.fullmatch(artist) or PLACEHOLDER_ARTIST.fullmatch(artist.strip()))
            and (numbered := re.match(r'\d{1,2}\s+(?=[^\W\d_])', title))
            and not re.match(rf'(\d\s*)?({BOOKS})\b', _folded(title)) and not MONTH_DATE.match(_folded(title))):
        # "2 Corinteni 06" keeps its book's number; "Various Artists" | "12 How Deep..." loses the track's
        title = title[numbered.end():]      # "312" | "13 De-as fi fost": a track's number before the title too
    title = _without_dates(_tidy_text(_without_dates(title)))
    sent_artist = _tidy_text(artist)
    artist = _artist_or_none(sent_artist, is_artist) or ''
    if not artist and (split := _split(title)):
        if ((CLITIC_HYPHEN.search(split[0]) and not CLITIC_HYPHEN.search(split[1]))
                or (_a_sentence(split[0]) and _a_name(split[1]) and not is_artist(split[0]))):
            split = split[1], split[0]       # "Schimba-mi inima - corul de copii SCLIPIRI": the title first
        named = _artist_or_none(_tidy_text(split[0]), is_artist) or ''
        # A name, or noise before the title ("2024 - Promo"); words that are no name stay in the title.
        if named or _filler(split[0]):
            artist, title = named, _tidy_text(split[1])
        # "Adi Kovaci - & Dodo Danciu - Puterea Crucii": the title starts with the artist's partner.
        if artist and JOINED_ARTIST.match(title) and (more := _split(title)):
            artist, title = f'{artist} {more[0]}', _tidy_text(more[1])
    from_nobody = bool(PLACEHOLDER_ARTIST.fullmatch(sent_artist.strip()))     # "Various" | "... (Alvis Barnett)"
    if not artist and (bracketed := _known_artist_in_brackets(
            title, lambda name: is_artist(name) or (from_nobody and _a_bracketed_name(name)))):
        artist, title = bracketed
    if not artist:
        words = title.split()
        for count in range(min(4, len(words) - 1), 1, -1):
            if is_artist(' '.join(words[:count])):
                artist, title = ' '.join(words[:count]), _tidy_text(' '.join(words[count:]))
                break
    elif len(title.split()) <= MAX_ARTIST_WORDS and is_artist(title) and not is_artist(artist):
        title, artist = artist, title
    if sent_artist and sent_artist != artist:
        title = _without(title, sent_artist)    # "Psalmul 115 - Psalmii" by "Psalmii", "Speranta vol - ..." by "Speranta"
    if artist:
        title, artist = _without(title, artist), _without(artist, title)
        song, _, credit = title.rpartition(' - ')
        if len(song) >= 3 and _names_only(credit) and _folded(artist) in _folded(credit):
            title = song        # "Un Mantuitor ni s-a dat - Sofia, Alin si Emima Timofte & TB Music"
        credit, _, song = title.partition(' - ')
        if len(song) >= 3 and _names_only(credit) and _folded(artist) in _folded(credit):
            title = song        # "Kate, Tessa & Emma Repede - A venit Isus" by Emma Repede
        if _plain(title) == _plain(artist):
            artist = ''             # a programme named in both ("Cuvântul lui Dumnezeu pentru astăzi")
    # After the split: before it, "Messis - a venit" may be an artist and a title.
    if artist and (cut := TRAILING_FEATURING.sub('', title)) and cut.count('(') == cut.count(')'):
        title = cut         # with the artist known, what follows "ft." is who sings with: not the title
    title = SPACED_HYPHEN.sub(lambda m: m.group(0).replace(' - ', '-').replace(' – ', '-'), title)
    title = _letters_back(_hyphens_back(title))
    if SPACED_LETTERS.fullmatch(title):
        title = title.replace(' ', '')          # "E M A N U E L" as "Emanuel"
        title = title.capitalize() if title.isupper() else title
    title = GENRE_TAG.sub('', INSTRUMENTAL_TAG.sub(' (Instrumental)', title)) or title
    if re.fullmatch(r'\([^()]+\)', title):
        title = title[1:-1].strip()     # "054 (HAINE SPECIALE)" without its track number: the title is in brackets
    title = COMMA_GLUED.sub(', ', title)      # "Filipeni 4:6,7" as "Filipeni 4:6, 7"; "10,000" stays
    title = re.sub(r'(?<![.\s])\.$', '', title)    # "Este Oare Iertare." without its period; "..." stays
    title = re.sub(r'(?<=[^\W\d_])(19|20)\d{2}$', '', title)     # "Pruncul Salvator2020"
    title = TRAILING_MARKS.sub('', title)     # "The Water Of Life %" (radio-old-christian-radio), "Te laud.mp3"
    if (twice := re.fullmatch(r'(?P<one>.+?)\s*(/|\s[-–]\s)\s*(?P<two>.+)', title)) and _folded(twice['one']) == _folded(twice['two']):
        title = twice['one']      # "EU VIN CURAND / EU VIN CURAND"
    title = house_spelling(_sentence_case(title, 2 if artist and is_artist(artist) else 3))
    title = title[:1].upper() + title[1:]
    artist = TRAILING_FEATURING.sub('', artist) or artist     # "Ryan Stevenson feat Gabe Real": who sings with
    artist = NAME_NUMBER.sub('', artist) or artist      # "David Lela (2)" is David Lela
    if artist and GROUP_FIRST.match(artist):
        artist = artist[:1].upper() + artist[1:]     # "grupul ELDAD" as "Grupul ELDAD"
    if title and (track := ALBUM_TRACK.search(title)):
        rest = title[:track.start()].strip()     # a choir's name or an album's before the track: no title
        if ALBUM_WORDS.search(_folded(rest)) or GROUP_FIRST.match(_folded(rest)):
            return None, None     # "Christmas Hymns Track 01"; "Tu esti raza mea de soare Track 10" keeps its title
        title = rest
    if title and FILE_FORMAT_TITLE.fullmatch(title):
        # "Mp3 @192 kbps" | "Mary Did You Know": the file's format sent as the title, the song's in the artist
        named = re.sub(r'^\d{1,3}\s+', '', artist or '')       # "06 go tell it on the mount": its track number
        if not named or is_artist(named) or PLACEHOLDER_TITLE.fullmatch(named):
            return None, None       # "12 Audio Track": no song named either
        named = house_spelling(_sentence_case(named, 2))
        return named[:1].upper() + named[1:], None
    if title and (PLACEHOLDER_TITLE.fullmatch(title) or _plain(title) in NOT_A_NAME):
        return None, None
    if title and not artist and ' ' in title and is_artist(title):
        return None, None     # "10" | "Cristian Vaduva": a known artist's name, no title sent
    if (not title or re.fullmatch(r'[\d\s.:-]+', title)) and artist and is_artist(artist):
        return None, None     # "LIGIA_BODEA" | "02": a known artist's track, its title not sent
    if not title or re.fullmatch(r'[\d\s.:-]+', title):
        # Only a name is left (a programme's, "DOR DE IZVOR - 27.09.2026"): it is what plays.
        return (artist[:1].upper() + artist[1:], None) if artist else (None, None)
    if STATION_AS_ARTIST.fullmatch(_folded(artist)):
        return title, None      # "9Fm" | "Tanar cu mintea intreaga - Bucuria - Advent": the station's own item, its title whole
    return title, name_case(artist) or None


# How a song's key reads a title or a name (services/song_variants.py key_of, artist_key): plain lowercase words,
# without diacritics or punctuation, "Iisus" as "Isus", none from "feat." on.
FEATURING = frozenset({'feat', 'ft', 'featuring'})
# Words that do not tell one recording of a song from another.
NOISE_WORDS = frozenset({'official', 'video', 'audio', 'lyric', 'lyrics', 'videoclip', 'oficial', 'remastered',
                         'remaster', 'live', 'hd', 'hq'})


def words(text: Optional[str]) -> list[str]:
    decomposed = unicodedata.normalize('NFKD', house_spelling(text or ''))
    plain = ''.join(c for c in decomposed if not unicodedata.combining(c)).casefold().replace('&', ' ')
    found = re.sub(r'[^\w]+', ' ', plain).replace('_', ' ').split()
    for index, word in enumerate(found):
        if word in FEATURING:
            return found[:index]
    return found


def title_words(title: Optional[str]) -> list[str]:
    return [w for w in words(title) if w not in NOISE_WORDS and not YEAR.fullmatch(w)]


# --- What is not a song: programmes, daily devotionals, sermons, talks, news, ads, Bible readings. ---------------
# The census of December 2026 (242,064 rows) found 28,148 songs' worth of them. Words songs use too were checked
# against those rows and left out, as each flagged songs: "păstor" ("Domnul mi-e păstor"), "vorbește", "rugăciune
# pentru", "cuvânt de", "mărturie", "identitate", "news", "talk", "weather".
PROGRAMME, TALK, BIBLE_READING = 'programme', 'talk', 'bible_reading'
BOOKS = ('geneza|exod|exodul|levitic|numeri|deuteronom|iosua|judecatori|rut|samuel|regi|cronici|ezra|neemia|estera|iov|'
         'imparati|imparatii|psalm|psalmul|psalmi|proverbe|eclesiast|cantarea cantarilor|isaia|ieremia|plangeri|'
         'ezechiel|daniel|osea|'
         'ioel|amos|obadia|iona|mica|naum|habacuc|tefania|hagai|zaharia|maleahi|matei|marcu|luca|ioan|faptele apostolilor|'
         'faptele|fapte|'
         'romani|corinteni|galateni|efeseni|filipeni|coloseni|tesaloniceni|timotei|tit|filimon|evrei|iacov|petru|'
         'iuda|apocalipsa|genesis|exodus|psalms?|proverbs|matthew|mark|luke|john|acts|romans|hebrews|revelation')
# Abbreviated, always with the dot: a reading when the title starts so ("1 Cor. 16 v. 14"); in a song's title
# ("Trust in the Lord (Prov. 3 v. 5-6)", Songtime Kids) it is the verse the song sings.
BOOKS_ABBREVIATED = r'(gen|ex|lev|deut|cron|prov|ecl|mat|fapt|rom|cor|gal|ef|fil|col|tes|tim|evr|iac|pet|apoc)\.'
BOOK_CHAPTER = re.compile(rf'^(\d\s*)?({BOOKS}|{BOOKS_ABBREVIATED})\s*\d+')
# A passage with its verses anywhere in a title ("Via lui Nabot - 1 Imparati 21 v1-16"): a sermon's.
VERSES = re.compile(rf'\b(\d\s*)?({BOOKS})\s+\d+\s*([:.,]\s*\d+\s*-\s*\d+|v\.?\s*\d+|\.\d+\.\d+)')     # "matei 28.18.20"
PSALM = re.compile(r'^psalm(ul|i|s)?\b')
# Who reads psalms under their own name, and how a reading's artist or verse reads ("Psalmul 143:10").
PSALM_READER = re.compile(r'\b(bogdan costea|marcel iures|citire\w*|bibliei|psalm\w*)\b')
PSALM_VERSE = re.compile(r'\d\s*[:.]\s*\d|\bv\.?\s*\d')
TALK_TITLE = re.compile(
    r'\b(ep(isod(ul)?)?\.?\s*\d+|predic(a|i)|sermon|studiu(l)? biblic|minutul de|meditati[aei]?|devotional|stiri|'
    r'jurnal|buletin|spot|promo|jingle(?! bells?)|reclama|anunt|emisiune(a)?|interviu|podcast|ora \d{1,2}\b|capitolul|'
    r'cap\.? ?\d+|reteta|valori culturale|editorial|mesaj(ul)? (de|zilei)|lectia|scoala de sabat|publicitate|'
    r'(itinerar|lecturi|lectura|lectii) biblic\w*|har prin cuvant|avanpremiera|stirile|momentele creatiei|'
    r'^conferint[aei]|universul ?copilariei|casuta cu povesti|in tara povestilor|atlasul lumii vii|^isus a spus$|'
    r'^margaritare\b.*\d|meserie fa?r?a? diploma?|mesaj biblic|biblia pas cu pas|mesajul \d+|civilizatii paralele|'
    r'verset\w*|^pcp \d+|lumina pe cararea vietii|cuvantul la vremea potrivita|^semnal\b|'
    r'biblia (audio|copiilor)|bibliacopiilor|ora de|program(ul)?|id statie|'
    r'radio ?(crestin|emanuel|vocea|el roi|filadelfia|philadelphia|rve|aripi))\b')
TALK_ARTIST = re.compile(r'\b(testament|biblia|biblie|predicator|max lucado|ghita mocan|vieti transformate|povestiri|'
                         r'(?<!muzica )radio|emisiun\w*|stiri|reclama|publicitate|jingle|spot|promo|joni eareckson|station id|^id$|'
                         r'episod\w*|john macarthur|david jeremiah|ganduri teologice|actualitatea religioasa|'
                         r'momentele creatiei|momentele \d+|universul ?copilariei|casuta cu povesti|in tara povestilor|'
                         r'verset\w*|cuvantul la vremea potrivita|lumina pe cararea vietii)\b')
DATED = re.compile(r'^\s*(\d{4}[.\-/]\d{2}[.\-/]\d{2}|\d{1,2}:\d{2}\b)')
MONTHS = ('ianuarie|februarie|martie|aprilie|mai|iunie|iulie|august|septembrie|octombrie|noiembrie|decembrie|ian|feb|'
          'mar|apr|iun|iul|aug|sept?|oct|nov|dec|january|february|march|april|may|june|july|october|november|december')
# Months written in full, as a day's reading starts ("Decembrie 10 - ..."); not "mai"/"may", also plain words.
DAY_FIRST_MONTHS = ('ianuarie|februarie|martie|aprilie|iunie|iulie|august|septembrie|octombrie|noiembrie|decembrie|'
                    'january|february|march|april|june|july|september|october|november|december')
# A month alone is no date ("March", the Nutcracker's): it takes a day or a year.
MONTH_DATE = re.compile(rf'^(\d{{1,2}}\s+({MONTHS})\b(\s+\d{{4}})?|({MONTHS})\s+\d{{4}})\s*$|^\d{{1,2}}\s+({MONTHS})\b|'
                        r'\b\d{1,2}[.]\d{2}[.]\d{4}\b|^\d{6}$'
                        rf'|^({DAY_FIRST_MONTHS})\s+\d{{1,2}}\s*[-–]'     # "Decembrie 10 - S-a sfârșit": a day's reading
                        r'|^\d{1,2}\.\d{1,2}\.\s.*\b(19|20)\d{2}\b')        # "10.12. dev 2021 mt1"
# A day and month in brackets: the day a reading or a meditation is for ("(9 dec.)").
DATED_IN_BRACKETS = re.compile(rf'\s*\(\s*\d{{1,2}}\s+({MONTHS})\b\.?(\s+\d{{4}})?\s*\)', re.IGNORECASE)
# A date in a title or a programme's name: "09 decembrie 2026", "9 dec", "09.12.2026", "2026-12-09".
DATE_TEXT = re.compile(rf'\b\d{{1,2}}\s+({MONTHS})\b\.?(\s+\d{{4}})?|\b\d{{1,2}}[./-]\d{{1,2}}[./-]\d{{2,4}}\b|'
                       r'\b\d{4}[.\-/]\d{2}[.\-/]\d{2}\b', re.IGNORECASE)
EPISODE = re.compile(r'\s*[(-]?\s*\b(ep|episodul|episod|editia|ed)\.?\s*\d+\)?', re.IGNORECASE)
DEVOTIONAL = re.compile(r'(pentru astazi|calendar de rugaciune|samanta buna|un gand pentru|painea zilnica|'
                        r'meditatia zilei|versetul zilei|gandul zilei|ganduri devotionale)')
SONG_INSIDE = re.compile(r' - .+\(\d{2}:\d{2}\)\s*$')
# A reading named by its translation or gospel: "Cap - Biblia NTR", "Evanghelia dupa Ioan".
READING = re.compile(r'\b(biblia (ntr|cornilescu|fidela|bva|dumitru cornilescu)|evanghelia dupa \w+ (\d+|cap))\b')
# A gospel named as the artist is its reading ("Evanghelia dupa Ioan" | "Cap 3"); as a title it may be a song.
READING_ARTIST = re.compile(r'^(evanghelia dupa \w+|noul testament|vechiul testament)\b')


def _folded(text: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFKD', text or '') if not unicodedata.combining(c)).lower().strip()


def not_a_song(title: Optional[str], artist: Optional[str],
               is_artist: Callable[[str], bool] = lambda name: False) -> str:
    """What a station's title and artist (as sent) name when it is not a song: PROGRAMME (a dated programme, a daily
    devotional, a programme's time slot), BIBLE_READING or TALK (a sermon, talk, news, ad, spot or station id);
    '' for a song. A psalm a known artist sings ("Frații Groza" | "Psalmul 103") is a song."""
    title, artist = (title or '').strip(), (artist or '').strip()
    plain_title, plain_artist = _folded(title).replace('_', ' '), _folded(artist).replace('_', ' ')
    if (DATED.search(title) or MONTH_DATE.search(plain_artist) or MONTH_DATE.search(plain_title)
            or DEVOTIONAL.search(plain_title) or DEVOTIONAL.search(plain_artist)):
        return PROGRAMME
    if CLOCK.fullmatch(artist):
        return '' if SONG_INSIDE.search(title) else PROGRAMME
    if DATED_IN_BRACKETS.search(plain_title):
        return TALK         # a day's reading or meditation: Traian Dorz's "Ce frumoase îți sunt picioarele (9 dec.)"
    if PSALM.match(plain_artist.strip()) and re.match(r'\d', plain_title):
        return BIBLE_READING        # "Psalmul" | "39, Biblia"
    if plain_title.startswith('fcbh ') or BOOK_CHAPTER.search(plain_title) or READING.search(plain_title) or (
            READING_ARTIST.search(plain_artist)) or (
            BOOK_CHAPTER.search(plain_artist) and re.search(r'\d', plain_title)):
        return '' if _sung_psalm(plain_title, artist, is_artist) else BIBLE_READING
    if SERIES_EPISODE.search(title or ''):
        return TALK         # "Raspandind mireasma crinului din vai - 08 _ Cand Duhul...": a sermon series' part
    if TALK_TITLE.search(plain_title) or TALK_ARTIST.search(plain_artist) or VERSES.search(plain_title):
        return TALK
    if plain_title.startswith('radio ') and not artist:
        return PROGRAMME        # a station's own programme ("Radio geografia")
    if not artist and (live := LIVE_BROADCAST.fullmatch(title.strip())) and len(live.group('name').split()) <= 3 \
            and _names_only(live.group('name')):
        return PROGRAMME        # "Betel Alcala LIVE": a church's live broadcast; "Amen Live" by Steven Curtis Chapman is a song
    return ''


# --- One artist's two titles that are one song: a typo, a title cut short, or words added. --------------------
# Words a title is sent with that make no other song ("... single", "... (cu text)").
ADDED_WORDS = frozenset({'single', 'cu', 'text', 'versuri', 'kbps', 'mp3', 'rfr', 'clip', 'nou', 'noua', 'new',
                         'premiera', 'edit', 'radio', 'version', 'versiunea', 'versiune', 'stereo'})
# A recording without the singing is never one song with the sung one.
WITHOUT_SINGING = frozenset({'instrumental', 'negativ', 'playback', 'karaoke', 'acompaniament', 'acapella'})
TYPO_EDITS, TYPO_MIN_CHARS, CUT_MIN_WORDS, MAX_ADDED_WORDS = 2, 12, 3, 2


def _edits(a: str, b: str, limit: int) -> int:
    """Levenshtein distance, counted up to `limit` + 1."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        if min(current) > limit:
            return limit + 1
        previous = current
    return previous[-1]


# A title's last word when a station cut it at an elision's hyphen ("El s" for "El s-a nascut").
CUT_AT_ELISION = frozenset('snmltd')


def one_song(a: str, b: str) -> Optional[str]:
    """When `a` and `b`, two titles of one artist, are one song, the title to keep; else None. One song: a letter
    or two apart (long titles; the better spelled kept, else the first in order), one cut short ("Când pe nori El va ve": the whole one
    kept), or one with a word or two added (the plain one kept when the words make no other song: "... single",
    else the longer, its end cut by a station). Never when their numbers differ ("Psalmul 23", "Psalmul 24") or
    one has no singing ("... instrumental")."""
    wa, wb = title_words(a), title_words(b)
    if not wa or not wb or wa == wb:
        return None
    if ([w for w in wa if w.isdigit()] != [w for w in wb if w.isdigit()]
            or WITHOUT_SINGING & set(wa) != WITHOUT_SINGING & set(wb)):
        return None
    (short, ws), (whole, wl) = sorted(((a, wa), (b, wb)), key=lambda pair: (len(pair[1]), len(' '.join(pair[1]))))
    added = len(wl) - len(ws)
    if len(ws) >= 2 and len(ws[-1]) == 1 and ws[-1] in CUT_AT_ELISION and wl[:len(ws)] == ws and added > 0:
        return whole        # "El s", "Speranta s": cross-one cuts its titles at the hyphen of "s-a"
    if len(ws) >= CUT_MIN_WORDS and wl[:len(ws)] == ws and 0 < added <= MAX_ADDED_WORDS:
        return short if set(wl[len(ws):]) <= ADDED_WORDS else whole
    if (len(ws) > CUT_MIN_WORDS and 0 <= added <= MAX_ADDED_WORDS and wl[:len(ws) - 1] == ws[:-1]
            and wl[len(ws) - 1] != ws[-1] and wl[len(ws) - 1].startswith(ws[-1])):
        return whole
    if dropped := _letters_dropped(a, b):
        return dropped      # "Peste Pmânt" is "Peste Pământ": rve-hunedoara drops ă, ș, ț
    base_a, base_b = SUBTITLE.sub('', a), SUBTITLE.sub('', b)
    if (base_a != a) != (base_b != b) and len(title_words(base_a)) >= 2 and title_words(base_a) == title_words(base_b):
        return min(a, b, key=lambda title: (-_diacritics(title), len(title)))     # "Clopote răsună (The Bells)"
    sa, sb = ' '.join(wa), ' '.join(wb)
    if min(len(sa), len(sb)) >= TYPO_MIN_CHARS and _edits(sa, sb, TYPO_EDITS) <= TYPO_EDITS:
        return min(a, b, key=lambda title: (-_diacritics(title), title))
    return None


def _diacritics(text: str) -> int:
    return sum(1 for c in unicodedata.normalize('NFKD', text or '') if unicodedata.combining(c))


# A subtitle in brackets at a title's end: "I Am Joseph (God Is With Us)".
SUBTITLE = re.compile(r'\s*\([^()]+\)\s*$')
DROPPABLE = frozenset('ăĂșȘțȚşŞţŢ')


def _letters_dropped(a: str, b: str) -> Optional[str]:
    """The whole title when the other is it with some of ă, ș, ț left out ("Sfânt eti", "El s-a nscut"), a
    station's that cannot send them; else None."""
    a, b = unicodedata.normalize('NFC', a), unicodedata.normalize('NFC', b)
    short, whole = sorted((a, b), key=len)
    if short == whole or len(short) < 5:
        return None
    letters = iter(whole)
    for char in short:      # `short` is `whole` with only droppable letters skipped
        for other in letters:
            if other == char:
                break
            if other not in DROPPABLE:
                return None
        else:
            return None
    return whole if all(c in DROPPABLE for c in letters) else None


# Words that name what kind of group an artist is, not who ("Grupul Elim" is "Elim"); "Frații", "Familia"
# stay: a family's group is not one of them.
GROUP_WORDS = frozenset({'grupul', 'grupl', 'grup', 'formatia', 'formatiei', 'trupa', 'band', 'corul', 'cor'})


# --- What is not an artist's name: the artists table holds people and groups only. ----------------------------
# From the census of December 2026 (46,107 artist names; 9,472 of them not an artist's, 60,852 songs).
DAYS = 'luni|marti|miercuri|joi|vineri|sambata|duminica|monday|tuesday|wednesday|thursday|friday|saturday|sunday'
# Books of the Bible that are not also a person's name: alone, they are a reading's ("Psalmul", "Geneza");
# "Daniel", "Samuel" or "Luca" alone may be someone.
BOOKS_NOT_NAMES = ('geneza|exod(ul)?|levitic(ul)?|numeri|deuteronom(ul)?|judecatori|regi|cronici|psalm(ul|ii|i|s)?|'
                   'proverbe(le)?|eclesiast(ul)?|cantarea cantarilor|plangeri(le)?|faptele apostolilor|fapte(le)?|'
                   'corinteni|galateni|efeseni|filipeni|coloseni|tesaloniceni|evrei|apocalipsa')
NOT_AN_ARTIST_TEXT = re.compile(
    r'#\s*\d|\bpodcast\b|\bep(isod(ul)?)?\.?\s*\d|\bepisod(ul)?\b|\bemisiune(a)?\b'          # episodes, podcasts
    rf'|^\d{{1,2}}\s+({MONTHS})\b|^({MONTHS})(\s+\d{{4}})?$|\d{{4}}[.\-/]\d{{2}}[.\-/]\d{{2}}'     # dates
    rf'|^({DAYS})\b|^\d{{1,2}}\s*[.-]?\s*({DAYS})\b'                                           # weekday slots
    rf'|^(\d\s*)?({BOOKS})\s*\d+|^(\d\s*)?({BOOKS_NOT_NAMES})$|\bbibli(a|e)\b|\btestament(ul)?\b|\btext biblic\b'
    r'|www\.|https?://|\.(ro|com|org|net)\b'                                                  # web addresses
    r'|\bradio\b|\bstatie\b|\bjingle\b|\bspot\b|\bpromo\b|\breclama\b|\bstiri\b'                      # stations, spots
    r'|\bpublicitate\b|\bstation id\b|^id$|^mix$'
    rf'|^\d{{4}}\s+({MONTHS})$'                                                                    # "2013 DEC"
    r'|^(unknown|various|necunoscut|artist|track|audio track|mp3|untitled|anonim|autor necunoscut|diverse)'
    r'(\s+artists?|\s+\d+)?$'                                                                    # placeholders
    r'|^(colinde?|cantari( crestine)?|muzica( crestina)?|instrumental[ae]?|worship|christmas( songs)?)$'  # genres
    r'|^[^\W\d_]{1,2}$')         # a word's piece ("Mi" of "Mi-e dor"); numbers: NOT_AN_ARTIST, YEAR (a band "1907")


def not_an_artist(name: Optional[str]) -> bool:
    """Whether a name sent as the artist is not a person's or a group's: an episode or podcast, a date or a
    weekday's programme slot, a Bible reading, a web address, a station, spot or jingle, a placeholder ("Unknown
    Artist") or a word's piece."""
    return bool(NOT_AN_ARTIST_TEXT.search(_folded(name or '')))
