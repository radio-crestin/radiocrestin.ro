"""audio_signature.py: fingerprint items get the PDT their audio played at, and windows go to Django
after each song change until it wants no more. A fake fingerprinter stands in for libchromaprint
(measured in the pod image: chromaprint_stream gives the same items fed in pieces or at once)."""
import base64
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "live_streaming", "scripts"))

import audio_signature as sig  # noqa: E402
from chromaprint_stream import SAMPLE_RATE  # noqa: E402

ITEM = 0.5
DELAY = 1.0


class FakeFingerprinter:
    """One item per ITEM seconds of audio after DELAY; item i is i."""

    item_seconds = ITEM
    delay_seconds = DELAY

    def __init__(self):
        self.samples = 0
        self.items_taken = 0

    def feed(self, pcm):
        self.samples += len(pcm) // 2
        ready = max(0, int((self.samples / SAMPLE_RATE - DELAY) / ITEM) + 1)
        new = list(range(self.items_taken, ready))
        self.items_taken = ready
        return new


def seconds_of_audio(seconds):
    return b"\0\0" * int(seconds * SAMPLE_RATE)


class SignatureStreamTests(unittest.TestCase):
    def test_items_are_dated_by_their_segment_even_after_lost_audio(self):
        stream = sig.SignatureStream(FakeFingerprinter)
        stream.add_segment(seconds_of_audio(6), 1000.0, run=1)
        # 4 s of audio were lost: the next segment's PDT jumps.
        stream.add_segment(seconds_of_audio(6), 1010.0, run=1)
        dated = dict((item, pdt) for pdt, item in stream.items)
        self.assertAlmostEqual(dated[0], 1001.0)        # DELAY into the first segment
        self.assertAlmostEqual(dated[9], 1005.5)
        self.assertAlmostEqual(dated[10], 1010.0)       # 6 s of stream: the second segment's start
        self.assertAlmostEqual(dated[21], 1015.5)

    def test_a_discontinuity_starts_a_new_fingerprint(self):
        stream = sig.SignatureStream(FakeFingerprinter)
        stream.add_segment(seconds_of_audio(6), 1000.0, run=1)
        stream.add_segment(seconds_of_audio(6), 2000.0, run=2)
        self.assertEqual([item for pdt, item in stream.items if pdt >= 2000], list(range(0, 10)))
        self.assertAlmostEqual(min(pdt for pdt, _ in stream.items if pdt >= 2000), 2001.0)

    def test_old_items_are_dropped(self):
        stream = sig.SignatureStream(FakeFingerprinter)
        for index in range(30):
            stream.add_segment(seconds_of_audio(6), 1000.0 + 6 * index, run=1)
        self.assertGreater(stream.items[0][0], 1000.0 + 6 * 29 - sig.KEEP_SECONDS - 1)


class SongWindowsTests(unittest.TestCase):
    def items(self, start, seconds):
        return [(start + i * ITEM, i) for i in range(int(seconds / ITEM))]

    def test_a_window_waits_for_twenty_seconds_of_the_song_and_reaches_back_before_its_title(self):
        windows = sig.SongWindows()
        windows.now_playing(("A - B", 100.0), 100.0)
        self.assertIsNone(windows.due(self.items(60, 55), ITEM))
        window = windows.due(self.items(60, 61), ITEM)
        # Stations' titles come seconds before or after their song: Django finds where it starts.
        self.assertAlmostEqual(window[0][0], 100.0 - sig.BEFORE_TITLE_SECONDS, delta=ITEM)
        self.assertGreater(window[-1][0], 100.0 + sig.WINDOW_SECONDS - 1)

    def test_a_window_is_the_newest_items_django_takes(self):
        windows = sig.SongWindows()
        windows.now_playing(("A - B", 100.0), 100.0)
        windows.sent_until = 150.0
        item = 0.124        # Chromaprint's spacing: 112 s are 903 items
        items = [(60 + i * item, i) for i in range(int(112 / item))]
        window = windows.due(items, item)
        self.assertEqual(len(window), sig.MAX_WINDOW_ITEMS)
        self.assertEqual(window[-1], items[-1])

    def test_windows_continue_until_django_wants_no_more_then_restart_with_the_next_song(self):
        windows = sig.SongWindows()
        windows.now_playing(("A - B", 100.0), 100.0)
        first = windows.due(self.items(100, 25), ITEM)
        windows.answered(first, {"want": True})
        self.assertIsNone(windows.due(self.items(100, 25), ITEM))
        second = windows.due(self.items(100, 50), ITEM)
        self.assertGreater(second[-1][0], first[-1][0] + sig.WINDOW_SECONDS - 1)
        windows.answered(second, {"want": False})
        self.assertIsNone(windows.due(self.items(100, 80), ITEM))
        windows.now_playing(("C - D", 200.0), 200.0)
        self.assertIsNotNone(windows.due(self.items(190, 40), ITEM))

    def test_an_unanswered_window_counts_against_the_song(self):
        windows = sig.SongWindows()
        windows.now_playing(("A - B", 0.0), 0.0)
        for _ in range(sig.MAX_WINDOWS_PER_SONG):
            window = windows.due(self.items(0, 400), ITEM)
            windows.answered(window, None)
            windows.sent_until = 0.0
        self.assertIsNone(windows.due(self.items(0, 400), ITEM))

    def test_a_window_never_spans_lost_audio(self):
        items = self.items(100, 15) + [(130 + i * ITEM, 100 + i) for i in range(int(22 / ITEM))]
        window = sig.SongWindows()
        window.now_playing(("A - B", 100.0), 100.0)
        self.assertGreaterEqual(window.due(items, ITEM)[0][0], 130)


class IdentificationTests(unittest.TestCase):
    def items(self, start, seconds):
        return [(start + i * ITEM, i) for i in range(int(seconds / ITEM))]

    def test_the_first_window_goes_once_there_are_twenty_seconds(self):
        identification = sig.Identification()
        self.assertIsNone(identification.due(self.items(100, 15), ITEM, 115))
        window = identification.due(self.items(100, 40), ITEM, 140)
        self.assertAlmostEqual(window[-1][0] - window[0][0], sig.IDENTIFY_SECONDS, delta=2 * ITEM)
        self.assertAlmostEqual(window[-1][0], 140, delta=ITEM)

    def test_the_next_goes_when_django_said(self):
        identification = sig.Identification()
        identification.answered({"identify_in": 20, "song_id": 7}, 1000)
        self.assertIsNone(identification.due(self.items(970, 40), ITEM, 1019))
        self.assertIsNotNone(identification.due(self.items(970, 50), ITEM, 1020))

    def test_an_older_django_or_a_failed_send_waits_and_tries_again(self):
        identification = sig.Identification()
        identification.answered({"want": True, "matched": []}, 1000)
        self.assertEqual(identification.next_at, 1000 + sig.IDENTIFY_DEFAULT_WAIT)
        identification.answered(None, 1000)
        self.assertEqual(identification.next_at, 1000 + sig.IDENTIFY_RETRY_WAIT)
        identification.answered({"identify_in": 0}, 1000)
        self.assertEqual(identification.next_at, 1000 + sig.IDENTIFY_DEFAULT_WAIT)
        identification.answered({"identify_in": 1}, 1000)
        self.assertEqual(identification.next_at, 1000 + sig.IDENTIFY_WAIT_BOUNDS[0])


class WindowBodyTests(unittest.TestCase):
    def test_an_identification_window_says_so(self):
        self.assertIs(sig.window_body([(100.0, 1)], 0.5, identify=True)["identify"], True)
        self.assertNotIn("identify", sig.window_body([(100.0, 1)], 0.5))

    def test_the_title_s_reading_time_goes_with_the_window(self):
        body = sig.window_body([(100.0, 1), (100.5, 2)], 0.5, title_read_at=90.25)
        self.assertEqual(body["title_read_at"], "1970-01-01T00:01:30.250+00:00")
        self.assertNotIn("title_read_at", sig.window_body([(100.0, 1)], 0.5))

    def test_items_are_little_endian_and_start_is_the_first_items_time(self):
        body = sig.window_body([(1_800_000_000.25, 1), (1_800_000_000.75, 0xFFFFFFFF)], ITEM)
        self.assertEqual(struct.unpack("<2I", base64.b64decode(body["items"])), (1, 0xFFFFFFFF))
        self.assertEqual(body["start"], "2027-01-15T08:00:00.250+00:00")
        self.assertEqual(body["item_seconds"], ITEM)


class PublishedAfterTests(unittest.TestCase):
    HISTORY = {"entries": [
        {"name": "a.ts", "pub_seq": 1, "published": True, "wall": 1.0},
        {"name": "b.ts", "pub_seq": 2, "published": True, "wall": 7.0},
        {"name": "c.ts", "published": False, "wall": 13.0},
        {"name": "d.ts", "pub_seq": 3, "published": True, "wall": 19.0},
    ]}

    def test_a_fresh_start_takes_only_the_newest_segment(self):
        self.assertEqual([e["name"] for e in sig.published_after(self.HISTORY, None)], ["d.ts"])

    def test_then_every_newly_published_one(self):
        self.assertEqual([e["name"] for e in sig.published_after(self.HISTORY, 1)], ["b.ts", "d.ts"])
        self.assertEqual(sig.published_after(None, 1), [])


if __name__ == "__main__":
    unittest.main()
