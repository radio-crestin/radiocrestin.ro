"""Lyrics lines timed by the words the transcription heard, with their times (listener.py).

The lines' words are matched, in order, to the words heard (difflib, on text.normalize). A line starts at
its first matched word and ends at its last; a line none of whose words was heard takes its place
between its neighbours. Against YouTube Music's own line times (same recording, 6 songs, 244 lines,
December 2026), MAI-Transcribe 2.5's words placed 91% of the lines, a median 0.25 s off, 0.18 s late:
starts are moved that much earlier, as a line shows just before it is sung. As good as forced alignment
on the separated vocals on a GPU (0.20 s against 0.21 s off, README.md#transcription), which the worker
did before.
"""
from dataclasses import dataclass
from difflib import SequenceMatcher
from statistics import median
from typing import Optional, Sequence

from . import text


@dataclass(frozen=True)
class TimedLine:
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class Alignment:
    lines: list[TimedLine]
    score: float       # the share of lines a heard word placed
    # Each line's words as written, with the time each was heard: [word, start, end], start and end None
    # for a word not heard. Times as heard (no lead), so a client can light each word as it is sung.
    words: list = ()

# Seconds a line shows before its first word is heard (YouTube Music's own times lead by this much).
LEAD_SECONDS = 0.18
# Fewer of the lines than this placed by heard words: the transcript is of something else.
MIN_PLACED_SHARE = 0.6
# A line's length when none of its neighbours tell (seconds).
DEFAULT_LINE_SECONDS = 3.0


def aligned(lines: Sequence[str], words: Sequence[tuple[float, float, str]]) -> Optional[Alignment]:
    """The lines timed by the words heard; score: the share of lines a heard word placed. None when
    too few are."""
    if not lines or not words:
        return None
    tokens, owner = [], []     # owner: (line, word) of each token
    for index, line in enumerate(lines):
        for position, word in enumerate(line.split()):
            for token in text.normalize(word).split():
                tokens.append(token)
                owner.append((index, position))
    heard = [(token, start, end) for start, end, word in words for token in text.normalize(word).split()]
    matcher = SequenceMatcher(None, tokens, [token for token, _, _ in heard], autojunk=False)
    starts: list[Optional[float]] = [None] * len(lines)
    ends: list[Optional[float]] = [None] * len(lines)
    heard_at: dict[tuple[int, int], list[float]] = {}
    for block in matcher.get_matching_blocks():
        for k in range(block.size):
            (line, position), (_, start, end) = owner[block.a + k], heard[block.b + k]
            if starts[line] is None:
                starts[line] = start
            ends[line] = end
            heard_at.setdefault((line, position), [start, end])[1] = end
    placed = [index for index, start in enumerate(starts) if start is not None]
    share = len(placed) / len(lines)
    if share < MIN_PLACED_SHARE:
        return None
    _fill(starts, ends, placed)
    def heard_word(index: int, position: int, word: str) -> list:
        start, end = heard_at.get((index, position), (None, None))
        return [word, None if start is None else round(start, 2), None if end is None else round(end, 2)]

    words_heard = [[heard_word(index, position, word) for position, word in enumerate(line.split())]
                   for index, line in enumerate(lines)]
    return Alignment([TimedLine(round(max(0.0, start - LEAD_SECONDS), 2), round(max(start, end), 2), line)
                      for start, end, line in zip(starts, ends, lines)], round(share, 3), words_heard)


def _fill(starts: list, ends: list, placed: list[int]) -> None:
    """Times for the lines no heard word placed: evenly between the placed lines around them; before
    the first and after the last, a usual line's length apart."""
    durations = [ends[i] - starts[i] for i in placed if ends[i] > starts[i]]
    usual = median(durations) if durations else DEFAULT_LINE_SECONDS
    first, last = placed[0], placed[-1]
    for index in range(first - 1, -1, -1):
        starts[index] = max(0.0, starts[index + 1] - usual)
        ends[index] = starts[index + 1]
    for before, after in zip(placed, placed[1:]):
        missing = after - before - 1
        if not missing:
            continue
        step = (starts[after] - ends[before]) / missing if starts[after] > ends[before] else 0.0
        for n, index in enumerate(range(before + 1, after)):
            starts[index] = ends[before] + n * step
            ends[index] = starts[index] + step
    for index in range(last + 1, len(starts)):
        starts[index] = ends[index - 1]
        ends[index] = starts[index] + usual
