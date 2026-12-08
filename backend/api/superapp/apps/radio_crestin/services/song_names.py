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
  found in the names we have (song_variants.py).

What no rule can tell (a swap between two unknown names, lost diacritics) is left to the lyrics
worker, which renames the song after it has heard it (song_recordings.py).
"""
import re
import unicodedata
from typing import Callable, Optional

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
    text = LOST_SI.sub(lambda m: 'și' if m.group(1) == 'i' and m.start() else 'Și', str(text or '').strip())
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


def _without_artist(title: str, artist: str) -> str:
    """The title without the artist repeated before or after it ("Puiu Chibici & Grupul Mesia - Israel")."""
    parts = [part.strip() for part in SEPARATOR.split(title)]
    kept = [part for part in parts if _plain(part) != _plain(artist)]
    return ' - '.join(kept) if kept and len(kept) < len(parts) else title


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
        title = _without_artist(title, artist)
    if not title or re.fullmatch(r'[\d\s.:-]+', title):
        # Only a name is left (a programme's, "DOR DE IZVOR - 27.09.2026"): it is what plays.
        return (artist, None) if artist else (None, None)
    return title, artist or None
