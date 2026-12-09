"""church-hub's song library (hub.radiocrestin.ro): Resurse Creștine's songs, as church-hub publishes them for other
programs, an OpenSong ZIP on its GitHub release rebuilt each day (church-hub's docs/managed-song-sources.md). The
hub's /songs page has no search endpoint: it searches its own copy in the browser. So the worker keeps a copy,
fetched again each day, and finds a song by the words sung in the recording: a hymnal's title is often its first
line, and many songs share a title, so the sung words find the song where a title would not (README.md#church-hub).

The worker shows the song's verses (people-written, they beat a transcript's words) timed by the words heard,
and links the song to its page on resursecrestine.ro, rebuilt from the number church-hub keeps in its file name, as
their source (their licence, CC BY-NC-SA, asks for that credit; the verses are never sent to LRCLIB).
"""
import io
import logging
import re
import threading
import time
import unicodedata
import zipfile
from array import array
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import requests

from . import text

logger = logging.getLogger(__name__)

LIBRARY_URL = ('https://github.com/radio-crestin/church-hub/releases/download/song-sources/'
               'resurse-crestine-opensong.zip')
REFRESH_SECONDS = 24 * 3600
# The songs sharing the most words with what is sung, whose lyrics are then compared with it.
CANDIDATES = 40
# A word in more songs than this tells them apart no better than "Doamne" does.
COMMON = 2000
CEDILLA = str.maketrans('şţŞŢ', 'șțȘȚ')
REPEAT_MARK = re.compile(r'\s*(?:/:|:/)\s*')
LABEL = re.compile(r'^(?:R|Refren|Cor)\s*:\s*', re.IGNORECASE)


@dataclass(frozen=True)
class HymnalSong:
    number: str     # its number on resursecrestine.ro
    title: str
    author: str
    lyrics: str     # verses in the order the hymnal sings them, a blank line between

    @property
    def url(self) -> str:
        return f'https://www.resursecrestine.ro/cantece/{self.number}/{slug(self.title)}'


def slug(title: str) -> str:
    """The page's name as resursecrestine.ro writes it: lowercase words, no diacritics, joined by hyphens."""
    plain = ''.join(c for c in unicodedata.normalize('NFKD', title) if not unicodedata.combining(c))
    return '-'.join(re.findall(r'[a-z0-9]+', plain.lower())) or 'cantec'


def _words(lyrics: str) -> set[str]:
    return {word for word in text.normalize(lyrics).split() if len(word) >= 4}


def _verse(lines: str) -> str:
    """A verse's sung lines: no chord or comment lines, repeat marks or "R:" labels."""
    kept = []
    for line in lines.splitlines():
        line = line.strip()
        if not line or line[0] in '.;':
            continue
        line = LABEL.sub('', REPEAT_MARK.sub(' ', line)).strip()
        if line:
            kept.append(line.translate(CEDILLA))
    return '\n'.join(kept)


def parse(data: bytes) -> list[HymnalSong]:
    """The songs of church-hub's OpenSong ZIP: those with a Resurse Creștine number and lyrics."""
    songs = []
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for name in archive.namelist():
            if not name.endswith('.opensong'):
                continue
            xml = archive.read(name).decode('utf-8', 'replace').replace('\r\n', '\n').replace('\r', '\n')
            field = lambda tag: (re.search(rf'<{tag}>(.*?)</{tag}>', xml, re.S) or [None, ''])[1].strip()
            number = re.search(r' - (\d+)$', field('source_filename'))
            verses = dict(re.findall(r'\[(\w+)\]\n(.*?)(?=\n\[\w+\]|\Z)', field('lyrics'), re.S))
            order = [label for label in field('presentation').split() if label in verses] or list(verses)
            lyrics = '\n\n'.join(verse for verse in (_verse(verses[label]) for label in order) if verse)
            if number and lyrics:
                songs.append(HymnalSong(number[1], field('title').translate(CEDILLA), field('author'), lyrics))
    return songs


def download(url: str = LIBRARY_URL) -> bytes:
    response = requests.get(url, timeout=300)
    response.raise_for_status()
    return response.content


class ChurchHub:
    """The library, kept in `folder` and fetched again once a day; a failed fetch keeps the copy there is."""

    def __init__(self, folder: Path, fetch: Callable[[], bytes] = download):
        self.path, self.fetch = Path(folder) / 'resurse-crestine-opensong.zip', fetch
        self._songs: list[HymnalSong] = []
        self._index: dict[str, array] = {}
        self._loaded_at = 0.0
        self._lock = threading.Lock()

    def find(self, sung: str, threshold: float) -> Optional[HymnalSong]:
        """The song whose lyrics are what is `sung` (text.similarity at least `threshold`), if the library has it."""
        songs, index = self._library()
        shared = Counter(number for word in _words(sung) for number in index.get(word, ()))
        scored = [(text.similarity(songs[number].lyrics, sung), number) for number, _ in shared.most_common(CANDIDATES)]
        similarity, best = max(scored, default=(0.0, None))
        return songs[best] if best is not None and similarity >= threshold else None

    def _library(self) -> tuple[list[HymnalSong], dict[str, array]]:
        with self._lock:
            if self._songs and time.time() - self._loaded_at < REFRESH_SECONDS:
                return self._songs, self._index
            data = self._fresh_copy()
            songs = parse(data)
            index: dict[str, array] = {}
            for number, song in enumerate(songs):
                for word in _words(song.lyrics):
                    index.setdefault(word, array('I')).append(number)
            self._index = {word: numbers for word, numbers in index.items() if len(numbers) <= COMMON}
            self._songs, self._loaded_at = songs, time.time()
            logger.info('church-hub library: %d songs', len(songs))
            return self._songs, self._index

    def _fresh_copy(self) -> bytes:
        """The ZIP, fetched again when the copy is a day old; the old copy when the fetch fails."""
        if not self.path.exists() or time.time() - self.path.stat().st_mtime >= REFRESH_SECONDS:
            try:
                data = self.fetch()
                self.path.parent.mkdir(parents=True, exist_ok=True)
                partial = self.path.with_suffix('.part')
                partial.write_bytes(data)
                partial.replace(self.path)
            except Exception as error:  # noqa: BLE001
                if not self.path.exists():
                    raise
                logger.warning('church-hub library not fetched (%s): the copy from %s stays', error,
                               time.ctime(self.path.stat().st_mtime))
        return self.path.read_bytes()
