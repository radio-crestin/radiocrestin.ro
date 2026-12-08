"""Lyrics as text: normalizing, comparing with what is sung, lines, and LRC."""
import difflib
import re
import unicodedata

# Section labels and repeat marks that are not sung: "[Refren]", "Refren:", "Strofa 2", "x2".
LABEL = re.compile(
    r'^\s*[\[(]?\s*(refren|refrenul|cor|strofa|strofă|verse|chorus|bridge|pre-?chorus|intro|outro|final|'
    r'punte|bis|solo|instrumental)\b[^\]\)]*[\])]?\s*:?\s*(x\s*\d+)?\s*$', re.IGNORECASE)
REPEAT = re.compile(r'\s*[\(\[]?\s*(x\s*\d+|\d+\s*x|bis)\s*[\)\]]?\s*$', re.IGNORECASE)
TIME_TAG = re.compile(r'\[\d{1,3}:\d{1,2}(?:[.:]\d{1,3})?\]')
# Romanian's comma-below letters; old fonts used cedillas.
CEDILLAS = str.maketrans({'ş': 'ș', 'Ş': 'Ș', 'ţ': 'ț', 'Ţ': 'Ț'})


def normalize(text: str) -> str:
    """Lowercase words without diacritics, punctuation or LRC times."""
    text = TIME_TAG.sub(' ', text or '').lower()
    text = ''.join(c for c in unicodedata.normalize('NFKD', text) if not unicodedata.combining(c))
    return ' '.join(re.findall(r'[a-z0-9]+', text))


def _bigrams(text: str) -> set[tuple[str, str]]:
    words = normalize(text).split()
    return set(zip(words, words[1:]))


def similarity(lyrics: str, sung: str) -> float:
    """How much `lyrics` are what is `sung` (a transcript): the F1 of their distinct word pairs.
    Pairs, not words: Christian songs share most of their words, rarely their phrases."""
    ours, theirs = _bigrams(lyrics), _bigrams(sung)
    if not ours or not theirs:
        return 0.0
    common = len(ours & theirs)
    if not common:
        return 0.0
    precision, recall = common / len(ours), common / len(theirs)
    return round(2 * precision * recall / (precision + recall), 3)


def sung_lines(lyrics: str) -> list[str]:
    """The lines to sing, in order: section labels and repeat marks dropped, blank lines kept as
    one blank between verses."""
    out: list[str] = []
    for raw in TIME_TAG.sub('', (lyrics or '').replace('\r\n', '\n')).split('\n'):
        line = ' '.join(raw.translate(CEDILLAS).split())
        if LABEL.match(line):
            line = ''
        line = REPEAT.sub('', line).strip()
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


def lrc(timed_lines: list[tuple[float, str]]) -> str:
    """LRC from (seconds, line) pairs; an empty line is a pause."""
    return '\n'.join(f'{lrc_time(seconds)} {line}'.rstrip() for seconds, line in timed_lines)


def same_song_title(a: str, b: str) -> float:
    """0-1: how alike two titles are, ignoring case, diacritics and punctuation."""
    return round(difflib.SequenceMatcher(None, normalize(a), normalize(b)).ratio(), 3)
