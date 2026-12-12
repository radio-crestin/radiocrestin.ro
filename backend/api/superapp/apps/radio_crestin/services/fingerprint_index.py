"""Finding a song by its sound: an index from fingerprint items to the recordings that have them.

A station's audio (a pod's ~20 s window: 161 Chromaprint items) is looked up item by item. KEY_BITS of
an item, the 18 bits that differ least between a recording and the same song on air (6-12% of the time
against 13-27% for the others, measured on 856 live windows of 83 plays, December 2026), name a bucket
(SongFingerprintBucket) listing every place a recording has an item with that key. Each place votes for
its recording and where the window would start in it; the recordings with most votes are then checked
bit by bit (audio_identification). Measured with 20,000 recordings (the study's 87, padded with scrambled
copies): the right recording was among the 5 with most votes for 95% of 20 s windows.

Every new or changed fingerprint is merged into the buckets by a task (tasks/index_song_fingerprints.py)
in batches: one recording touches ~1800 buckets spread over the whole table. The table is UNLOGGED for
that reason (no WAL); Postgres empties it after a crash, and upsert() then indexes every fingerprint again.
A fingerprint indexed twice (the worker processed its song again) leaves its old places behind: they only
add votes the bit by bit check turns down.
"""
import struct
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Iterable, Sequence

from django.db import transaction
from django.utils import timezone

from ..models import SongFingerprintBucket, SongRecording

KEY_BITS = (1, 2, 3, 7, 9, 11, 15, 18, 19, 20, 21, 25, 26, 27, 28, 29, 30, 31)
POSTING = struct.Struct('<IH')          # recording id, item index
# Items past this index (2.2 hours in) are not indexed: a uint16.
MAX_ITEM_INDEX = 65535
# Recordings merged at once: a batch's places are held in memory (~6 bytes each, ~1800 a recording).
# Measured with 20,000 recordings indexed: one recording merges in 0.12 s, a batch of 2000 in 36 s
# (every bucket rewritten once), so the whole index is rebuilt in ~6 minutes.
BATCH = 2000
# Buckets read or written per query.
KEY_CHUNK = 5000
# A bucket this full is an item every recording has (silence, a held tone): no evidence, not voted.
MAX_BUCKET_PLACES = 5000
# Places vote on where the window starts in two-item steps: a match one item off still counts.
VOTE_STEP = 2
MIN_VOTES = 3


@dataclass(frozen=True)
class Candidate:
    recording_id: int
    offset: int         # the recording's item that the window's item 0 would be
    votes: int


def _byte_tables() -> tuple[list[int], ...]:
    """For each byte of an item, the KEY_BITS its 256 values set: key_of is four lookups."""
    tables = []
    for byte in range(4):
        table = []
        for value in range(256):
            key = 0
            for position, bit in enumerate(KEY_BITS):
                if bit // 8 == byte and value >> (bit % 8) & 1:
                    key |= 1 << position
            table.append(key)
        tables.append(table)
    return tuple(tables)


_LOW, _SECOND, _THIRD, _HIGH = _byte_tables()


def key_of(item: int) -> int:
    return _LOW[item & 255] | _SECOND[item >> 8 & 255] | _THIRD[item >> 16 & 255] | _HIGH[item >> 24 & 255]


def items_of(data: bytes) -> tuple[int, ...]:
    return struct.unpack(f'<{len(data) // 4}I', data[:len(data) // 4 * 4])


def places_by_key(recordings: Iterable[tuple[int, bytes]]) -> dict[int, bytearray]:
    """Each key's places in the fingerprints `recordings` ((id, fingerprint) pairs), packed."""
    places: dict[int, bytearray] = defaultdict(bytearray)
    for recording_id, fingerprint in recordings:
        for index, item in enumerate(items_of(fingerprint)[:MAX_ITEM_INDEX + 1]):
            places[key_of(item)] += POSTING.pack(recording_id, index)
    return places


def _merge(places: dict[int, bytearray]) -> None:
    keys = sorted(places)
    for start in range(0, len(keys), KEY_CHUNK):
        chunk = keys[start:start + KEY_CHUNK]
        with transaction.atomic():
            existing = {bucket.key: bucket for bucket in
                        SongFingerprintBucket.objects.select_for_update().filter(key__in=chunk)}
            for bucket in existing.values():
                bucket.postings = bytes(bucket.postings) + bytes(places[bucket.key])
            SongFingerprintBucket.objects.bulk_update(existing.values(), ['postings'], batch_size=1000)
            SongFingerprintBucket.objects.bulk_create(
                [SongFingerprintBucket(key=key, postings=bytes(places[key])) for key in chunk if key not in existing],
                batch_size=1000)


def _emptied() -> bool:
    """The buckets are gone while fingerprints say they are indexed: Postgres emptied the table."""
    return (not SongFingerprintBucket.objects.exists()
            and SongRecording.objects.filter(fingerprint_indexed_at__isnull=False).exists())


def upsert(seconds: float = 0) -> int:
    """Merges fingerprints not in the index yet, a batch of BATCH at a time, until none is left or
    `seconds` have passed (one batch at least); returns how many. The caller runs one at a time
    (tasks/index_song_fingerprints.py)."""
    if _emptied():
        SongRecording.objects.filter(fingerprint_indexed_at__isnull=False).update(fingerprint_indexed_at=None)
    indexed, deadline = 0, time.monotonic() + seconds
    while indexed == 0 or time.monotonic() < deadline:
        read_at = timezone.now()
        pending = list(SongRecording.objects
                       .filter(fingerprint__isnull=False, fingerprint_indexed_at__isnull=True)
                       .order_by('id').values_list('id', 'fingerprint')[:BATCH])
        if not pending:
            break
        _merge(places_by_key((recording_id, bytes(fingerprint)) for recording_id, fingerprint in pending))
        # A fingerprint stored again since it was read is merged again by the next batch.
        SongRecording.objects.filter(id__in=[recording_id for recording_id, _ in pending],
                                     updated_at__lte=read_at).update(fingerprint_indexed_at=timezone.now())
        indexed += len(pending)
    return indexed


def delete() -> None:
    """Empties the index: every fingerprint is merged again (after a change of KEY_BITS)."""
    SongFingerprintBucket.objects.all().delete()
    SongRecording.objects.filter(fingerprint_indexed_at__isnull=False).update(fingerprint_indexed_at=None)


def candidates(items: Sequence[int], top: int = 5) -> list[Candidate]:
    """The `top` recordings whose fingerprints have most of `items` in the same order, each with where
    the window would start in it; MIN_VOTES at least."""
    keys = [key_of(item) for item in items]
    places = {key: POSTING.iter_unpack(bytes(postings)) for key, postings in
              SongFingerprintBucket.objects.filter(key__in=set(keys)).values_list('key', 'postings')
              if len(postings) <= MAX_BUCKET_PLACES * POSTING.size}
    places = {key: list(found) for key, found in places.items()}
    votes = Counter()
    for index, key in enumerate(keys):
        for recording_id, item_index in places.get(key, ()):
            votes[recording_id, (item_index - index) // VOTE_STEP] += 1
    best, seen = [], set()
    for (recording_id, step), count in votes.most_common():
        if count < MIN_VOTES or len(best) == top:
            break
        if recording_id not in seen:
            seen.add(recording_id)
            best.append(Candidate(recording_id, step * VOTE_STEP, count))
    return best
