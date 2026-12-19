"""Chromaprint over a continuous audio stream, through libchromaprint (ctypes).

The same fingerprint as `lyrics_worker/fingerprint.py` computes for a song's recording,
so the backend can find where in the recording the live audio is (services/audio_sync.py).

A fingerprint is a list of 32-bit items, one every `item_seconds` (~0.124 s); item `i`
describes the audio from `delay_seconds + i * item_seconds`. Feeding the stream in pieces gives
exactly the items one long feed gives: the context is kept between pieces
(`chromaprint_clear_fingerprint` drops the items handed out, not the audio state).
"""
import ctypes
import ctypes.util

# Chromaprint resamples everything to this; feeding it at this rate skips its resampler.
SAMPLE_RATE = 11025
CHANNELS = 1
# CHROMAPRINT_ALGORITHM_DEFAULT (TEST2): what AcoustID and fpcalc use.
ALGORITHM = 1


def _library() -> ctypes.CDLL:
    path = ctypes.util.find_library('chromaprint') or 'libchromaprint.so.1'
    lib = ctypes.CDLL(path)
    lib.chromaprint_new.argtypes = [ctypes.c_int]
    lib.chromaprint_new.restype = ctypes.c_void_p
    lib.chromaprint_free.argtypes = [ctypes.c_void_p]
    lib.chromaprint_start.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
    lib.chromaprint_feed.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    lib.chromaprint_finish.argtypes = [ctypes.c_void_p]
    lib.chromaprint_clear_fingerprint.argtypes = [ctypes.c_void_p]
    lib.chromaprint_get_raw_fingerprint.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(ctypes.POINTER(ctypes.c_uint32)), ctypes.POINTER(ctypes.c_int)]
    lib.chromaprint_dealloc.argtypes = [ctypes.c_void_p]
    lib.chromaprint_get_item_duration.argtypes = [ctypes.c_void_p]
    lib.chromaprint_get_delay.argtypes = [ctypes.c_void_p]
    return lib


class Fingerprinter:
    """One audio stream: feed 16-bit mono PCM at SAMPLE_RATE, take the new items."""

    _lib = None

    def __init__(self):
        if Fingerprinter._lib is None:
            Fingerprinter._lib = _library()
        self._ctx = self._lib.chromaprint_new(ALGORITHM)
        if not self._ctx or not self._lib.chromaprint_start(self._ctx, SAMPLE_RATE, CHANNELS):
            raise RuntimeError('chromaprint could not start')
        rate = float(SAMPLE_RATE)
        self.item_seconds = self._lib.chromaprint_get_item_duration(self._ctx) / rate
        self.delay_seconds = self._lib.chromaprint_get_delay(self._ctx) / rate
        self.items_taken = 0

    def feed(self, pcm: bytes) -> list[int]:
        """The items completed by `pcm` (little-endian int16 samples)."""
        samples = len(pcm) // 2
        if samples and not self._lib.chromaprint_feed(self._ctx, pcm[:samples * 2], samples):
            raise RuntimeError('chromaprint could not take the audio')
        return self._take()

    def finish(self) -> list[int]:
        """The last items, from the audio still buffered; the stream ends."""
        if not self._lib.chromaprint_finish(self._ctx):
            raise RuntimeError('chromaprint could not finish')
        return self._take()

    def _take(self) -> list[int]:
        items_ptr = ctypes.POINTER(ctypes.c_uint32)()
        size = ctypes.c_int()
        if not self._lib.chromaprint_get_raw_fingerprint(self._ctx, ctypes.byref(items_ptr), ctypes.byref(size)):
            raise RuntimeError('chromaprint has no fingerprint')
        try:
            items = items_ptr[:size.value]
        finally:
            self._lib.chromaprint_dealloc(items_ptr)
        if items:
            self._lib.chromaprint_clear_fingerprint(self._ctx)
            self.items_taken += len(items)
        return items

    def close(self):
        if self._ctx:
            self._lib.chromaprint_free(self._ctx)
            self._ctx = None

    def __del__(self):
        self.close()
