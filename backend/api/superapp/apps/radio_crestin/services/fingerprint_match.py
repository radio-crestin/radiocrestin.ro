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
