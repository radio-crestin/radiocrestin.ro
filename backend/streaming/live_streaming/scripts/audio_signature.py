"""Audio fingerprints of what this pod publishes, so Django can time the apps' synced lyrics.

Every segment the playlist rewriter publishes (dvr_history.json, with the PROGRAM-DATE-TIME the
apps play it at) is decoded to 11 kHz mono and fed to one continuous Chromaprint stream
(chromaprint_stream.py); each fingerprint item gets the PDT its audio played at. Measured on a
station's segments: ~0.3% of a core (decoding ~0.26%, Chromaprint ~0.03%).

After each song change (index.json, metadata_monitor.py), every WINDOW_SECONDS a window is sent to
Django: the audio from BEFORE_TITLE_SECONDS before the title to now, the newest MAX_WINDOW_ITEMS at
most. It starts before the title because stations' titles come up to 16 s before or after the song
(measured): Django finds where the song starts in it as well as where it is in the song's recording.
Windows go on until Django answers `want: false` (it found 0:00 of the recording and a later window
measured the rate it plays at, or the song has no recording yet) or MAX_WINDOWS_PER_SONG were sent.
Django stores when the recording's 0:00 played, its rate and when the song started to be heard
(services/audio_sync.py); the apps time lyrics from them. Each window also says when the title was
read (`title_read_at`, before the station's delay offset): Django sets the offset from it.

Apart from those, an identification window (the newest IDENTIFY_SECONDS, `identify: true`) goes when
Django's last answer said (`identify_in`): every 5 minutes while the station's metadata is fine, every
20 s while it is missing or stale, when Django finds the song by its sound and shows it
(services/audio_identification.py). Nothing more is decoded for it.

AUDIO_SIGNATURE=0 turns it off (entrypoint.sh does not start it).
"""
import base64
import json
import os
import struct
import subprocess
import sys
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from chromaprint_stream import SAMPLE_RATE, Fingerprinter

SEGMENTS_DIR = Path("/data/hls/aac")
HISTORY_PATH = SEGMENTS_DIR / "dvr_history.json"
METADATA_PATH = Path("/data/metadata/index.json")
POLL_SECONDS = 2
WINDOW_SECONDS = 20
BEFORE_TITLE_SECONDS = 25
# Django takes at most 500 items (62 s; views/pod_audio_signature_api.py).
MAX_WINDOW_ITEMS = 500
# Enough for the rate, measured 100 s after the first window found (services/audio_sync.py).
MAX_WINDOWS_PER_SONG = 10
# Items older than this are dropped: a window never reaches further back (MAX_WINDOW_ITEMS).
KEEP_SECONDS = 90
# Consecutive items further apart than this (beyond one item) sit across lost audio: a window
# must not span them, as Django counts its items from the first one's time.
MAX_ITEM_GAP = 0.05
DECODE_TIMEOUT = 15
# Identification windows: their length, the wait when Django's answer names none (an older Django),
# the wait after a failed send, and the bounds of any wait.
IDENTIFY_SECONDS = 20
IDENTIFY_DEFAULT_WAIT = 300
IDENTIFY_RETRY_WAIT = 60
IDENTIFY_WAIT_BOUNDS = (10, 3600)


class Timeline:
    """Where the fingerprinter's stream time is on the PDT clock: each fed segment's samples start
    at its own PDT, so a PDT jump (lost audio) is followed exactly."""

    def __init__(self):
        self._spans: deque[tuple[int, float, int]] = deque()   # (first sample, pdt, samples)

    def add(self, first_sample: int, pdt: float, samples: int) -> None:
        self._spans.append((first_sample, pdt, samples))
        while len(self._spans) > 64:
            self._spans.popleft()

    def pdt_at(self, sample: float) -> float | None:
        for first, pdt, count in reversed(self._spans):
            if sample >= first:
                return pdt + (sample - first) / SAMPLE_RATE
        return None


class SignatureStream:
    """The fingerprint items of the published audio, each with the PDT it played at."""

    def __init__(self, fingerprinter_factory=Fingerprinter):
        self._factory = fingerprinter_factory
        self.items: deque[tuple[float, int]] = deque()
        self._start(None)

    def _start(self, run) -> None:
        self._fingerprinter = self._factory()
        self._timeline = Timeline()
        self._fed = 0
        self._run = run
        # Items whose audio starts where the fed audio ends: the next segment says when it played.
        self._undated: list[tuple[float, int]] = []

    def add_segment(self, pcm: bytes, pdt: float, run) -> None:
        """Feeds one published segment; `run` changes when its audio does not follow the last
        segment's (a discontinuity), which starts a new fingerprint."""
        if run != self._run:
            self._start(run)
        samples = len(pcm) // 2
        self._timeline.add(self._fed, pdt, samples)
        self._fed += samples
        fingerprinter = self._fingerprinter
        new = fingerprinter.feed(pcm)
        first_index = fingerprinter.items_taken - len(new)
        self._undated += [
            ((fingerprinter.delay_seconds + (first_index + offset) * fingerprinter.item_seconds) * SAMPLE_RATE, item)
            for offset, item in enumerate(new)]
        still_undated = []
        for sample, item in self._undated:
            item_pdt = self._timeline.pdt_at(sample) if sample < self._fed else None
            if item_pdt is None:
                still_undated.append((sample, item))
            else:
                self.items.append((item_pdt, item))
        self._undated = still_undated
        while self.items and self.items[0][0] < pdt - KEEP_SECONDS:
            self.items.popleft()

    @property
    def item_seconds(self) -> float:
        return self._fingerprinter.item_seconds


def contiguous_tail(items, item_seconds: float) -> list[tuple[float, int]]:
    """The newest items with no lost audio between them."""
    tail = list(items)
    for index in range(len(tail) - 1, 0, -1):
        if abs(tail[index][0] - tail[index - 1][0] - item_seconds) > MAX_ITEM_GAP:
            return tail[index:]
    return tail


class SongWindows:
    """Which windows to send for the song playing now."""

    def __init__(self):
        self.song = None
        self.started_at = 0.0
        self.title_read_at = None
        self.wanted = False
        self.sent = 0
        self.sent_until = 0.0

    def now_playing(self, song, started_at: float, title_read_at: float | None = None) -> None:
        if song != self.song:
            self.song, self.started_at, self.title_read_at = song, started_at, title_read_at
            self.wanted, self.sent, self.sent_until = True, 0, 0.0

    def due(self, items, item_seconds: float) -> list[tuple[float, int]] | None:
        """The window to send now, or None: once WINDOW_SECONDS of new audio came since the title
        (or the last window), the audio from BEFORE_TITLE_SECONDS before the title."""
        if not self.wanted or self.sent >= MAX_WINDOWS_PER_SONG:
            return None
        tail = contiguous_tail(items, item_seconds)
        since = max(self.sent_until, self.started_at)
        fresh = [entry for entry in tail if entry[0] > since]
        if not fresh or fresh[-1][0] - fresh[0][0] < WINDOW_SECONDS - item_seconds:
            return None
        window = [entry for entry in tail if entry[0] >= self.started_at - BEFORE_TITLE_SECONDS]
        return window[-MAX_WINDOW_ITEMS:]

    def answered(self, window, answer: dict | None) -> None:
        self.sent += 1
        self.sent_until = window[-1][0]
        if answer is not None and answer.get('want') is False:
            self.wanted = False


class Identification:
    """When to send the next identification window: as soon as there is a whole one, then when
    Django's last answer said."""

    def __init__(self):
        self.next_at = None

    def due(self, items, item_seconds: float, now: float) -> list[tuple[float, int]] | None:
        if self.next_at is not None and now < self.next_at:
            return None
        tail = contiguous_tail(items, item_seconds)
        if not tail or tail[-1][0] - tail[0][0] < IDENTIFY_SECONDS - item_seconds:
            return None
        return [entry for entry in tail if entry[0] > tail[-1][0] - IDENTIFY_SECONDS]

    def answered(self, answer: dict | None, now: float) -> None:
        if answer is None:
            wait = IDENTIFY_RETRY_WAIT
        else:
            wait = answer.get("identify_in", IDENTIFY_DEFAULT_WAIT)
        low, high = IDENTIFY_WAIT_BOUNDS
        self.next_at = now + min(max(float(wait or IDENTIFY_DEFAULT_WAIT), low), high)


def window_body(window, item_seconds: float, title_read_at: float | None = None, identify: bool = False) -> dict:
    start = datetime.fromtimestamp(window[0][0], tz=timezone.utc)
    items = struct.pack(f'<{len(window)}I', *(item for _, item in window))
    body = {
        "start": start.isoformat(timespec="milliseconds"),
        "item_seconds": item_seconds,
        "items": base64.b64encode(items).decode(),
    }
    if title_read_at:
        body["title_read_at"] = datetime.fromtimestamp(title_read_at, tz=timezone.utc).isoformat(
            timespec="milliseconds")
    if identify:
        body["identify"] = True
    return body


def decode(path: Path) -> bytes:
    """A segment's audio as 16-bit mono PCM at Chromaprint's rate; b'' when it cannot be read."""
    try:
        return subprocess.run(
            ["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(path),
             "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le", "pipe:1"],
            capture_output=True, timeout=DECODE_TIMEOUT, check=False).stdout
    except (OSError, subprocess.TimeoutExpired):
        return b""


def _read_json(path: Path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def published_after(history, last_seq):
    """Published history entries after media sequence `last_seq`, oldest first; only the newest
    when `last_seq` is None (a fresh start skips the backlog)."""
    entries = [e for e in (history or {}).get("entries", [])
               if e.get("published") and isinstance(e.get("pub_seq"), int)]
    if last_seq is None:
        return entries[-1:]
    return [e for e in entries if e["pub_seq"] > last_seq]


def run() -> None:
    import django_api_client

    stream = SignatureStream()
    windows = SongWindows()
    identification = Identification()
    last_seq, history_mtime = None, 0.0
    print(f"audio_signature: {WINDOW_SECONDS}s windows after each song change", flush=True)
    while True:
        current = (_read_json(METADATA_PATH) or {}).get("current") or {}
        if current.get("started_at"):
            windows.now_playing((current.get("raw"), current.get("started_at")), float(current["started_at"]),
                                current.get("detected_at"))
        try:
            mtime = HISTORY_PATH.stat().st_mtime
        except OSError:
            mtime = 0.0
        if mtime != history_mtime:
            history_mtime = mtime
            for entry in published_after(_read_json(HISTORY_PATH), last_seq):
                last_seq = entry["pub_seq"]
                pcm = decode(SEGMENTS_DIR / entry["name"])
                if pcm:
                    stream.add_segment(pcm, float(entry["wall"]), entry.get("disc"))
        window = windows.due(stream.items, stream.item_seconds)
        if window:
            answer = django_api_client.report_audio_signature(
                window_body(window, stream.item_seconds, windows.title_read_at))
            windows.answered(window, answer)
        window = identification.due(stream.items, stream.item_seconds, time.time())
        if window:
            answer = django_api_client.report_audio_signature(
                window_body(window, stream.item_seconds, identify=True))
            identification.answered(answer, time.time())
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        sys.exit(0)
