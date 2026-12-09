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
- the word "și" its station's server sent as "?i" ("Jeanina Iva?cu - Astazi vin ?i"); other lost letters are
  found in the names we have (song_variants.py);
- the Name in the Orthodox spelling: we write "Isus", endings and case kept ("Iisuse, Tu ești viața mea"), in
  titles only (an artist's name is theirs); the lyrics worker writes it the same way (its text.house_spelling);
- text a server encoded wrong (`repaired`), as the songs played in the week to December 9, 2026 showed it:
  "PersonalitÄ?È?i", "Childrenâ€™s", "Taina inimii \x96 Naomi si George Vartej", "Canta\ufffdi",
  "Lucian &amp;Adelina", "Veniţi" (cedilla), "Noapte Sfântã", "(www.iertare.ro)", "VENITI SA NE INCHINAM".

What no rule can tell (a swap between two unknown names, lost diacritics) is left to the lyrics
worker, which renames the song after it has heard it (song_recordings.py).
"""
import html
import re
import unicodedata
from typing import Callable, Optional

# UTF-8 read as Windows-1252, sequence by sequence: a whole string is undone at once (repaired), but a
# server that also lost bytes leaves pieces ("PersonalitÄ?È?i").
MOJIBAKE = {
    'Ä\x83': 'ă', 'Äƒ': 'ă', 'Ä\x82': 'Ă', 'Ä‚': 'Ă', 'Ã¢': 'â', 'Ã‚': 'Â', 'Ã®': 'î', 'ÃŽ': 'Î',
    'È\x99': 'ș', 'È™': 'ș', 'È\x98': 'Ș', 'È˜': 'Ș', 'È\x9b': 'ț', 'È›': 'ț', 'È\x9a': 'Ț', 'Èš': 'Ț',
    'ÅŸ': 'ș', 'Åž': 'Ș', 'Å£': 'ț', 'Å¢': 'Ț', 'Ã©': 'é', 'Ã¨': 'è', 'Ã¡': 'á', 'Ã¶': 'ö', 'Ã¼': 'ü',
    'â€™': '’', 'â€˜': '‘', 'â€œ': '“', 'â€\x9d': '”', 'â€“': '–', 'â€”': '—', 'Ä?': 'ă', 'È?': '?', 'Ã?': '?',
}
MOJIBAKE_RE = re.compile('|'.join(re.escape(piece) for piece in sorted(MOJIBAKE, key=len, reverse=True)))
# Windows-1252 punctuation read as Latin-1 control characters; other control characters are dropped.
CONTROL = {'\x91': '‘', '\x92': '’', '\x93': '“', '\x94': '”', '\x96': '–', '\x97': '—'}
CONTROL_RE = re.compile(r'[\x00-\x1f\x7f-\x9f]')
CEDILLA = str.maketrans({'ş': 'ș', 'Ş': 'Ș', 'ţ': 'ț', 'Ţ': 'Ț', 'ã': 'ă', 'Ã': 'Ă'})
WEB_ADDRESS = re.compile(r'\(?\b(https?://|www\.)\S+?\)?(?=\s|$|\))\)?', re.IGNORECASE)

CLOCK = re.compile(r'\d{1,2}[:.]\d{2}')
DURATION = re.compile(r'\s*\(\d{1,2}:\d{2}\)\s*$')
LEADING_CLOCK = re.compile(r'^\d{1,2}:\d{2}\s+')
# "17. ", "7.Dorin", "03 ", "11 - ", "@ ": a track number (not "10.000 motive", "12 Apostoli", "1907").
TRACK_NUMBER = re.compile(r'^(\d{1,3}\s*[.)]\s*(?=\D)|0\d\s+|\d{1,3}\s+-\s+|@\s*)')
ALBUM_ONLY = re.compile(r'^(cd|disc|vol(ume)?)\.?\s*\d+$', re.IGNORECASE)
ALBUM_MARKS = re.compile(r'\s*[-–,(]?\s*\b(vol(ume)?\.?\s*\d+|nr\.?\s*\d+|cd\s*\d+)\b.*$', re.IGNORECASE)
NOISE = re.compile(r'\s*[(\[|]?\s*\b(official\s+(music\s+|lyric\s+)?(video|audio)|lyric\s+video|lyrics?|'
                   r'videoclip(\s+oficial)?|audio\s+oficial|remaster(ed)?)\b\s*[)\]]?', re.IGNORECASE)
# "A - B", "A – B", "A | B", "A- B", "A -B": a separator a title rarely holds otherwise.
SEPARATOR = re.compile(r'\s+[-–|]\s+|\s*\|\s*|(?<=\w)[-–]\s+|\s+[-–](?=\w)')
# "Coca Saroni-Ești ...": no spaces, so only between a name (two to five capitalized words) and a
# capitalized title; Romanian hyphens ("m-a", "Ne-om", "într-o") are followed by small letters.
NAME = r"(?:[A-ZĂÂÎȘȚŞŢ][\w'.]*|și|si|&|and)"
GLUED = re.compile(rf'^({NAME}(?:\s+{NAME}){{1,4}})-(?=[A-ZĂÂÎȘȚŞŢ])(.+)$')
# A track number, a date or a time where the artist should be ("07", "081226", "12.00 003"); bands named
# by a number ("1907", "477") stay.
NOT_AN_ARTIST = re.compile(r'\d{1,2}|\d{5,}|[\d\s]*[.:][\d\s.:]*')
YEAR = re.compile(r'(19|20)\d{2}')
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


def _sentence_case(text: str) -> str:
    """A title in capitals ("VENITI SA NE INCHINAM") as a sentence; short ones may be names ("BBSO")."""
    letters = [c for c in text if c.isalpha()]
    if len(text.split()) < 3 or not letters or any(c.islower() for c in letters):
        return text
    words = (text[0] + text[1:].lower()).split(' ')
    return ' '.join(w[:1].upper() + w[1:] if w.casefold().strip('.,!?;:') in CAPITALIZED else w for w in words)


def repaired(text: str) -> str:
    """Text a station's server encoded wrong, put right (see the module's list)."""
    text = _undo_double_utf8(html.unescape(text))
    text = MOJIBAKE_RE.sub(lambda m: MOJIBAKE[m.group(0)], text)
    text = CONTROL_RE.sub(lambda m: CONTROL.get(m.group(0), ''), text)
    text = re.sub(r'\s\ufffd\s', ' – ', text)
    text = re.sub(r'(?<=\w)\ufffd(?=s\b)', '’', text).replace('\ufffd', '?')
    return WEB_ADDRESS.sub(' ', text.translate(CEDILLA))


def spaced(text: str) -> str:
    """No space before a comma and one after it (not inside "10,000"), spaces around "&", none inside
    brackets."""
    text = re.sub(r'\s+([,;!?])', r'\1', text)
    text = re.sub(r'([,;])(?!\s|\d)|(?<=\D)([,;])(?=\d)', lambda m: f'{m.group(1) or m.group(2)} ', text)
    text = re.sub(r'\s*&\s*', ' & ', text)
    text = re.sub(r'([(\[])\s+', r'\1', re.sub(r'\s+([)\]])', r'\1', text))
    return ' '.join(text.split()).strip(' ,;')


# "?i": "și" with its "ș" lost by a station's server (Latin-1 has no ș or ț).
LOST_SI = re.compile(r'(?<![\w?])\?([iI])(?![\w?])')


def _tidy_text(text: Optional[str]) -> str:
    text = LOST_SI.sub(lambda m: 'și' if m.group(1) == 'i' and m.start() else 'Și', repaired(str(text or '')).strip())
    text = spaced(' '.join(text.replace('_', ' ').split()))
    text = DURATION.sub('', LEADING_CLOCK.sub('', text))
    text = TRACK_NUMBER.sub('', NOISE.sub(' ', text))
    return ' '.join(text.split()).strip(' -–|')


def _artist_or_none(text: str, is_artist: Callable[[str], bool]) -> Optional[str]:
    text = ALBUM_MARKS.sub('', text).strip(' -–|,')
    if not text or _plain(text) in NOT_A_NAME or ALBUM_ONLY.fullmatch(text) or NOT_AN_ARTIST.fullmatch(text):
        return None
    # A year ("2024 - Promo RadioSOS"), unless it is a band's name ("1907").
    return None if YEAR.fullmatch(text) and not is_artist(text) else text


def _split(title: str) -> Optional[tuple[str, str]]:
    """(artist, title) from "artist - title" with any separator, or None."""
    parts = SEPARATOR.split(title, maxsplit=1)
    if len(parts) == 2 and parts[0].strip() and parts[1].strip():
        return parts[0].strip(), parts[1].strip()
    glued = GLUED.match(title)
    return (glued.group(1), glued.group(2)) if glued else None


def _without(text: str, other: str) -> str:
    """`text` without `other` repeated in it after a separator: the artist in the title ("Puiu Chibici &
    Grupul Mesia - Israel"), or the title in the artist ("FBCP Worship – Joy To the World")."""
    parts = [part.strip() for part in SEPARATOR.split(text)]
    kept = [part for part in parts if _plain(part) != _plain(other)]
    return ' - '.join(kept) if kept and len(kept) < len(parts) else text


def tidy(title: Optional[str], artist: Optional[str],
         is_artist: Callable[[str], bool] = lambda name: False) -> tuple[Optional[str], Optional[str]]:
    """(title, artist) put right; title None when nothing in it is a song's title.
    `is_artist(name)`: whether `name` is a known artist's (song_variants.known_artist): one that many songs
    name as their artist and few as their title, so a station that swaps the two does not make one."""
    title, artist = ' '.join(str(title or '').split()), ' '.join(str(artist or '').split())
    if CLOCK.fullmatch(artist):
        artist = ''
    if ALBUM_MARKS.search(title) and artist and not ALBUM_MARKS.search(artist):
        title, artist = artist, title
    title = _tidy_text(title)
    artist = _artist_or_none(_tidy_text(artist), is_artist) or ''
    if not artist and (split := _split(title)):
        artist, title = _artist_or_none(_tidy_text(split[0]), is_artist) or '', _tidy_text(split[1])
        # "Adi Kovaci - & Dodo Danciu - Puterea Crucii": the title starts with the artist's partner.
        if artist and JOINED_ARTIST.match(title) and (more := _split(title)):
            artist, title = f'{artist} {more[0]}', _tidy_text(more[1])
    if not artist:
        words = title.split()
        for count in range(min(4, len(words) - 1), 1, -1):
            if is_artist(' '.join(words[:count])):
                artist, title = ' '.join(words[:count]), _tidy_text(' '.join(words[count:]))
                break
    elif len(title.split()) <= MAX_ARTIST_WORDS and is_artist(title) and not is_artist(artist):
        title, artist = artist, title
    if artist:
        title, artist = _without(title, artist), _without(artist, title)
    title = house_spelling(_sentence_case(title))
    title = title[:1].upper() + title[1:]
    if not title or re.fullmatch(r'[\d\s.:-]+', title):
        # Only a name is left (a programme's, "DOR DE IZVOR - 27.09.2026"): it is what plays.
        return (artist, None) if artist else (None, None)
    return title, artist or None
