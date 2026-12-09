"""Lyrics as text: normalizing, comparing with what is sung, lines, and LRC."""
import difflib
import re
import unicodedata

# Section labels and repeat marks that are not sung: "[Refren]", "Refren:", "Strofa 2", "x2".
LABEL = re.compile(
    r'^\s*[\[(]?\s*(refren|refrenul|cor|strofa|strofă|verse|chorus|bridge|pre-?chorus|intro|outro|final|'
    r'punte|bis|solo|instrumental)\b[^\]\)]*[\])]?\s*:?\s*(x\s*\d+)?\s*$', re.IGNORECASE)
REPEAT = re.compile(r'\s*[\(\[]?\s*(x\s*\d+|\d+\s*x|bis)\s*[\)\]]?\s*$', re.IGNORECASE)
# Romanian songbooks' repeat signs around the lines sung twice: "/: Sufletu-mi înviorezi," ... "Tu mă duci :/".
REPEAT_SIGNS = re.compile(r'^\s*/+\s*:\s*|\s*:\s*[/\\]+\s*$')
TIME_TAG = re.compile(r'\[\d{1,3}:\d{1,2}(?:[.:]\d{1,3})?\]')
# Romanian's comma-below letters; old fonts used cedillas.
CEDILLAS = str.maketrans({'ş': 'ș', 'Ş': 'Ș', 'ţ': 'ț', 'Ţ': 'Ț'})


# The Name as we write it: "Isus", not the Orthodox "Iisus"; its endings stay (Iisuse → Isuse, IISUSULUI → ISUSULUI).
IISUS = re.compile(r'\b([Ii])[Ii](?=sus|SUS)')


def house_spelling(text: str) -> str:
    """Text as we show it: "Iisus" written "Isus"."""
    return IISUS.sub(r'\1', text or '')


def normalize(text: str) -> str:
    """Lowercase words without diacritics, punctuation or LRC times (and "Iisus" as "Isus")."""
    text = house_spelling(TIME_TAG.sub(' ', text or '')).lower()
    text = ''.join(c for c in unicodedata.normalize('NFKD', text) if not unicodedata.combining(c))
    return ' '.join(re.findall(r'[a-z0-9]+', text))


# Letters a piece of sound is compared by: a sung song's transcript gets words wrong ("bostorul" for
# "păstorul") but keeps most of their letters.
GRAM = 5


def _grams(text: str) -> set[str]:
    letters = normalize(text)
    return {letters[i:i + GRAM] for i in range(len(letters) - GRAM + 1)}


def similarity(lyrics: str, sung: str) -> float:
    """How much `lyrics` are what is `sung` (a transcript), 0-1: the overlap (Dice) of their
    distinct 5-letter pieces, spaces included. Against MAI-Transcribe 2.5's transcripts (15 songs with
    YouTube Music's lyrics, December 2026): a song's own lyrics 0.78-0.99, another song's at most 0.157
    (two Christmas carols sharing their words). Qwen3-ASR's rougher transcripts, used before, gave the
    own lyrics as little as 0.085."""
    ours, theirs = _grams(lyrics), _grams(sung)
    if not ours or not theirs:
        return 0.0
    return round(2 * len(ours & theirs) / (len(ours) + len(theirs)), 3)


def sung_lines(lyrics: str) -> list[str]:
    """The lines to sing, in order: section labels and repeat marks dropped, blank lines kept as
    one blank between verses."""
    out: list[str] = []
    for raw in TIME_TAG.sub('', (lyrics or '').replace('\r\n', '\n')).split('\n'):
        line = ' '.join(raw.translate(CEDILLAS).split())
        if LABEL.match(line):
            line = ''
        line = REPEAT_SIGNS.sub('', REPEAT.sub('', line)).strip()
        if line or (out and out[-1]):
            out.append(line)
    while out and not out[-1]:
        out.pop()
    return out


def plain(lines: list[str]) -> str:
    return '\n'.join(lines).strip()


def lrc_time(seconds: float) -> str:
    centis = max(0, round(seconds * 100))
    return f'[{centis // 6000:02d}:{centis // 100 % 60:02d}.{centis % 100:02d}]'


def lrc_lines(synced: str) -> list[str]:
    """The words of LRC's timed lines, in order, without its pauses (empty lines)."""
    lines = (TIME_TAG.sub('', line).strip() for line in (synced or '').splitlines() if TIME_TAG.match(line.strip()))
    return [line for line in lines if line]


def lrc(timed_lines: list[tuple[float, str]]) -> str:
    """LRC from (seconds, line) pairs; an empty line is a pause."""
    return '\n'.join(f'{lrc_time(seconds)} {line}'.rstrip() for seconds, line in timed_lines)


def same_song_title(a: str, b: str) -> float:
    """0-1: how alike two titles are, ignoring case, diacritics and punctuation."""
    return round(difflib.SequenceMatcher(None, normalize(a), normalize(b)).ratio(), 3)


# Common words that tell a song's language from its lyrics (as `normalize` writes them).
COMMON_WORDS = {
    'ro': frozenset('si de la pe cu ca nu mai tu eu el este esti sunt ma mi te ne ce sa am al ta tau mea meu lui '
                    'doamne domnul isus'.split()),
    'en': frozenset('the and you of to is my me your be it for lord jesus god will all with that he his are we '
                    'our'.split()),
}
# A transcript with fewer words of its own (beyond the title it was given) heard nothing sung.
MIN_SUNG_WORDS = 12


def language_of(lyrics: str) -> str:
    """'ro' or 'en' when the lyrics' common words say so clearly, else ''."""
    words = normalize(lyrics).split()
    counts = {code: sum(word in common for word in words) for code, common in COMMON_WORDS.items()}
    best = max(counts, key=counts.get)
    rest = max(count for code, count in counts.items() if code != best)
    return best if counts[best] >= 5 and counts[best] >= 2 * rest else ''


def heard_singing(transcript: str, context: str) -> bool:
    """Whether a transcript holds what is sung: a speech model that cannot hear a song answers with
    the title it was given, a credit, or another script ("Păstorul meu" came back as the title, and
    as Chinese, from Qwen3-ASR-0.6B left to find the language)."""
    given = set(normalize(context).split())
    return sum(word not in given for word in normalize(transcript).split()) >= MIN_SUNG_WORDS


# Words in upload titles that name no song.
UPLOAD_NOISE = {'official', 'oficial', 'video', 'videoclip', 'audio', 'lyric', 'lyrics', 'versuri', 'live', 'hd', '4k',
                'music', 'muzica', 'clip', 'cover', 'feat', 'ft'}


def _words(text: str) -> set[str]:
    return {word for word in normalize(text).split() if len(word) > 1}


def _found(word: str, words: set[str]) -> bool:
    """`word` or a spelling of it (Isus, Iisus) is among `words`."""
    return word in words or any(difflib.SequenceMatcher(None, word, other).ratio() >= 0.8 for other in words)


def names_song(title: str, artist: str, upload_title: str, upload_names: str = '') -> bool:
    """Whether an upload names the station's song: most words of the song's title are in the
    upload's title or names (artists, channel), or most of the upload title's own words (not the
    artist's) are in the song's title, which may hold extra words ("live", the place). Most, not half:
    "Unde ești Domnul meu" shares only "meu" with "Păstorul meu"; and "Acel ce va birui - Frații din
    Bărbulești" names the artist, not the song "El va reveni". It checks the small model's choice with
    what text an upload cannot talk its way past."""
    song, upload = _words(title), _words(f'{upload_title} {upload_names}')
    named = _words(upload_title) - UPLOAD_NOISE - _words(artist)
    if not song:
        return False
    return (2 * sum(_found(word, upload) for word in song) > len(song)
            or bool(named) and 2 * sum(_found(word, song) for word in named) > len(named))
