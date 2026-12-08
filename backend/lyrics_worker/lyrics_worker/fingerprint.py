"""A recording's Chromaprint fingerprint, as the streaming pods compute the stations' audio's
(backend/streaming/live_streaming/scripts/chromaprint_stream.py, copied into the image): the backend
finds the pods' windows in it to learn when the recording started on a station."""
import base64
import struct
from pathlib import Path

from . import audio

try:
    from chromaprint_stream import SAMPLE_RATE, Fingerprinter
except ImportError:  # running from the repository: the pods' module, where it lives
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'streaming' / 'live_streaming' / 'scripts'))
    from chromaprint_stream import SAMPLE_RATE, Fingerprinter


def of_file(path: Path) -> dict:
    """The fingerprint as the backend stores it: base64 little-endian uint32 items, their spacing,
    and when item 0 is in the recording."""
    fingerprinter = Fingerprinter()
    try:
        items = fingerprinter.feed(audio.pcm16(path, SAMPLE_RATE)) + fingerprinter.finish()
        return {
            'items': base64.b64encode(struct.pack(f'<{len(items)}I', *items)).decode(),
            'item_seconds': fingerprinter.item_seconds,
            'delay_seconds': fingerprinter.delay_seconds,
        }
    finally:
        fingerprinter.close()
