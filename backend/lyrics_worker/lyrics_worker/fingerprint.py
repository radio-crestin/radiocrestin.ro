"""A recording's Chromaprint fingerprint, as the streaming pods compute the stations' audio's
(backend/streaming/live_streaming/scripts/chromaprint_stream.py, copied into the image): the backend
finds the pods' windows in it to learn when the recording started on a station."""
import base64
import struct
from array import array
from pathlib import Path

from . import audio

try:
    from chromaprint_stream import SAMPLE_RATE, Fingerprinter
except ImportError:  # running from the repository: the pods' module, where it lives
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'streaming' / 'live_streaming' / 'scripts'))
    from chromaprint_stream import SAMPLE_RATE, Fingerprinter


# The recording's sound starts at its first 50 ms louder than -40 dBFS.
FRAME_SECONDS = 0.05
SOUND_RMS = 0.01


def of_file(path: Path) -> dict:
    """The fingerprint as the backend stores it: base64 little-endian uint32 items, their spacing,
    when item 0 is in the recording, and where its sound starts (a station that plays it from its
    beginning starts the song there)."""
    pcm = audio.pcm16(path, SAMPLE_RATE)
    fingerprinter = Fingerprinter()
    try:
        items = fingerprinter.feed(pcm) + fingerprinter.finish()
        return {
            'items': base64.b64encode(struct.pack(f'<{len(items)}I', *items)).decode(),
            'item_seconds': fingerprinter.item_seconds,
            'delay_seconds': fingerprinter.delay_seconds,
            'sound_start_seconds': sound_start(pcm, SAMPLE_RATE),
        }
    finally:
        fingerprinter.close()


def sound_start(pcm: bytes, rate: int) -> float:
    """Seconds of silence before the sound of `pcm` (little-endian int16 mono)."""
    samples = array('h')
    samples.frombytes(pcm[:len(pcm) // 2 * 2])
    frame = round(rate * FRAME_SECONDS)
    loud = (SOUND_RMS * 32768) ** 2 * frame
    for start in range(0, len(samples) - frame + 1, frame):
        if sum(x * x for x in samples[start:start + frame]) > loud:
            return round(start / rate, 3)
    return 0.0
