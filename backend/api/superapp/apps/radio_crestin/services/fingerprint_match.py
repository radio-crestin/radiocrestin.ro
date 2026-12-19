"""Where a few seconds of live audio sit in a song's recording, from their Chromaprint fingerprints.

Pure Python (no numpy): called once or twice per song a station plays (services/audio_sync.py).
A fingerprint is a list of 32-bit items, one every ~0.124 s. Two fingerprints of the same audio,
even through other codecs, gains and EQ, agree on most bits of each item; unrelated audio agrees
on about half. The match is the offset with the fewest differing bits (bit error rate, BER).
"""
from collections import Counter
from dataclasses import dataclass
from typing import Optional, Sequence

# At or under this BER the live audio is that part of the recording. Unrelated audio scores ~0.5;
# the same recording through radio playout and two lossy codecs ~0.1-0.25 (measured).
MATCH_BER = 0.35
# The best offset must beat the best unrelated one (more than 2 s away) by this much: a song's
# repeated chorus matches twice, and then neither is trusted.
MIN_MARGIN = 0.04
# Offsets whose exact items agree most often are tried first; a full scan follows when none
# convinces.
VOTED_CANDIDATES = 8
# The full scan compares every SCAN_STEP-th item, then refines around the best offsets.
SCAN_STEP = 4
SCAN_REFINE = 3
# Fewer live items than this overlapping the recording is no evidence.
MIN_OVERLAP_ITEMS = 60


@dataclass(frozen=True)
class Match:
    offset: int        # recording item that live item 0 is
    ber: float         # share of differing bits at that offset
    margin: float      # how much worse the best unrelated offset scores


# placed(): a window that may begin before the song (the end of the song before it) is placed by
# its newest TAIL_ITEMS (~20 s); of their CANDIDATES best places, the one under which the window
# differs least from the recording wins, compared over the same stretch: from the earliest second
# any of them hears the song (SECOND_ITEMS, ~1 s, heard under HEARD_BER). A repeated part of a song
# (a chorus, a bar) places the tail as well as the right place does, but the window around it then
# matches worse.
TAIL_ITEMS = 161
CANDIDATES = 4
SECOND_ITEMS = 8
HEARD_BER = 0.33
RUN_SHARE = 0.7
# The winner must differ from the recording by this share of bits less than the next place, or the
# window is ambiguous (a later, longer one decides).
MIN_BER_MARGIN = 0.02
# Heard from this many items of the recording on, the station played it from its beginning: the
# first items already describe its first 2.6 s (Chromaprint's delay), and a fade-in or the song
# before fading out makes the first second or two differ.
FROM_START_ITEMS = 3 * SECOND_ITEMS
# The newest seconds must be the recording: most of the tail's, or the station plays another
# version of the song than our recording (only parts of it match), which then times nothing.
MIN_TAIL_HEARD = 0.8


@dataclass(frozen=True)
class Placement:
    offset: int        # recording item that live item 0 is
    ber: float         # share of differing bits over the seconds heard
    first: int         # live item from which the window is the recording, through its end
    from_start: bool   # the recording is heard from its first second: the station played its start


def second_bers(reference: Sequence[int], live: Sequence[int], offset: int) -> list[Optional[float]]:
    """For each ~1 s of `live`: the share of bits differing from the recording at `offset`; None
    where the recording has no items (before its start, after its end)."""
    bers = []
    for i in range(0, len(live) - SECOND_ITEMS + 1, SECOND_ITEMS):
        k = i + offset
        if k < 0 or k + SECOND_ITEMS > len(reference):
            bers.append(None)
            continue
        differing = sum((live[i + j] ^ reference[k + j]).bit_count() for j in range(SECOND_ITEMS))
        bers.append(differing / (32 * SECOND_ITEMS))
    return bers


def heard_seconds(reference: Sequence[int], live: Sequence[int], offset: int) -> list[Optional[bool]]:
    """For each ~1 s of `live`: whether it is the recording at `offset`; None where the recording has
    no items."""
    return [None if ber is None else ber < HEARD_BER for ber in second_bers(reference, live, offset)]


def _run_to_end(flags: list[Optional[bool]]) -> tuple[int, int]:
    """(first second, seconds heard from it) of the recording through the newest second: the
    earliest heard second from which at least RUN_SHARE of the seconds are heard. Seconds that differ
    from our copy (a quiet bridge, another mix) do not end it; the song before it does."""
    first, best_heard, heard, total = len(flags), 0, 0, 0
    for index in range(len(flags) - 1, -1, -1):
        if flags[index] is None:
            break
        total += 1
        if flags[index]:
            heard += 1
            if heard >= RUN_SHARE * total:
                first, best_heard = index, heard
    return first, best_heard


def placed(reference: Sequence[int], live: Sequence[int],
           near: Optional[int] = None, search: Optional[int] = None) -> Optional[Placement]:
    """Where the window `live` is in the recording and from which item it is the recording, or None
    when no place clearly wins. `near` and `search` limit the places tried for live item 0."""
    tail_start = max(0, len(live) - TAIL_ITEMS)
    tail = live[tail_start:]
    lowest, highest = MIN_OVERLAP_ITEMS - len(tail), len(reference) - MIN_OVERLAP_ITEMS
    if near is not None and search is not None:
        lowest, highest = max(lowest, near + tail_start - search), min(highest, near + tail_start + search)
    if highest < lowest:
        return None
    tried = {}
    for offset in [o for o in _voted_offsets(reference, tail) if lowest <= o <= highest] + \
            _scanned_offsets(reference, tail, lowest, highest):
        for shifted in range(offset - 1, offset + 2):
            if lowest <= shifted <= highest and shifted not in tried:
                tried[shifted] = bit_error_rate(reference, tail, shifted)
    places = []
    for offset, ber in sorted(tried.items(), key=lambda pair: pair[1]):
        if ber > MATCH_BER or len(places) == CANDIDATES:
            break
        if all(abs(offset - other) > SECOND_ITEMS for other, _ in places):
            places.append((offset, ber))
    scored = []
    for tail_offset, _ in places:
        offset = tail_offset - tail_start
        bers = second_bers(reference, live, offset)
        flags = [None if ber is None else ber < HEARD_BER for ber in bers]
        first, _ = _run_to_end(flags)
        tail_flags = flags[tail_start // SECOND_ITEMS:]
        if sum(1 for flag in tail_flags if flag) >= MIN_TAIL_HEARD * max(1, len(tail_flags)):
            scored.append((offset, first, bers))
    if not scored:
        return None
    # Each place's share of differing bits from where the earliest of them hears the song.
    since = min(first for _, first, _ in scored)
    ranked = sorted((sum(0.5 if ber is None else ber for ber in bers[since:]) / max(1, len(bers) - since), offset, first, bers)
                    for offset, first, bers in scored)
    if len(ranked) > 1 and ranked[1][0] - ranked[0][0] < MIN_BER_MARGIN:
        return None
    _, offset, first, bers = ranked[0]
    heard = [ber for ber in bers[first:] if ber is not None and ber < HEARD_BER]
    first_item = first * SECOND_ITEMS
    return Placement(offset=offset, ber=round(sum(heard) / len(heard), 4), first=first_item,
                     from_start=first_item + offset < FROM_START_ITEMS)


def bit_error_rate(reference: Sequence[int], live: Sequence[int], offset: int, step: int = 1) -> float:
    """Share of differing bits between `live` and `reference` shifted by `offset`; 1.0 when they
    overlap too little to say."""
    start = max(0, -offset)
    stop = min(len(live), len(reference) - offset)
    if stop - start < MIN_OVERLAP_ITEMS:
        return 1.0
    indexes = range(start, stop, step)
    differing = sum((live[i] ^ reference[i + offset]).bit_count() for i in indexes)
    return differing / (32 * len(indexes))


def _voted_offsets(reference: Sequence[int], live: Sequence[int]) -> list[int]:
    positions: dict[int, list[int]] = {}
    for index, item in enumerate(reference):
        positions.setdefault(item, []).append(index)
    votes = Counter(j - i for i, item in enumerate(live) for j in positions.get(item, ()))
    return [offset for offset, _ in votes.most_common(VOTED_CANDIDATES)]


def _scanned_offsets(reference: Sequence[int], live: Sequence[int], lowest: int, highest: int) -> list[int]:
    coarse = sorted(range(lowest, highest + 1),
                    key=lambda offset: bit_error_rate(reference, live, offset, SCAN_STEP))
    return coarse[:SCAN_REFINE]


def find(reference: Sequence[int], live: Sequence[int],
         near: Optional[int] = None, search: Optional[int] = None) -> Optional[Match]:
    """The offset of `live` inside `reference`, or None when it is not there (or not surely).

    `near` and `search` limit the offsets tried to `near ± search` items, as when the song's
    start is known within a minute.
    """
    lowest, highest = MIN_OVERLAP_ITEMS - len(live), len(reference) - MIN_OVERLAP_ITEMS
    if near is not None and search is not None:
        lowest, highest = max(lowest, near - search), min(highest, near + search)
    if highest < lowest:
        return None

    def scored(offsets):
        best = {}
        for offset in offsets:
            for shifted in range(offset - 1, offset + 2):
                if lowest <= shifted <= highest and shifted not in best:
                    best[shifted] = bit_error_rate(reference, live, shifted)
        return best

    tried = scored(o for o in _voted_offsets(reference, live) if lowest <= o <= highest)
    if not tried or min(tried.values()) > MATCH_BER:
        tried.update(scored(_scanned_offsets(reference, live, lowest, highest)))
    offset, ber = min(tried.items(), key=lambda pair: pair[1])
    if ber > MATCH_BER:
        return None
    # Two seconds away is another place in the song: its best score is the competition.
    distance = round(2 / 0.1238)
    others = [score for other, score in tried.items() if abs(other - offset) > distance]
    if len(others) < 3:
        sample = range(lowest, highest + 1, max(1, (highest - lowest) // 40))
        others += [bit_error_rate(reference, live, o, SCAN_STEP) for o in sample if abs(o - offset) > distance]
    margin = (min(others) if others else 0.5) - ber
    if margin < MIN_MARGIN:
        return None
    return Match(offset=offset, ber=round(ber, 4), margin=round(margin, 4))
