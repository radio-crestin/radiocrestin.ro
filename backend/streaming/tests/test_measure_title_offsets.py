"""tools/measure_title_offsets.py: reads the DVR playlist and finds how far the
published song starts are from where the audio changes (numpy for that part)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

import measure_title_offsets as mt  # noqa: E402

try:
    import numpy as np
except ImportError:  # a tool's dependency, not the streaming image's
    np = None

URL = "https://hls.example/hls/a/dvr.m3u8"


def playlist(count: int, song_at: int, gap_at: int | None = None) -> str:
    lines = ["#EXTM3U",
             f'#EXT-X-DATERANGE:ID="song-1",START-DATE="2026-12-22T00:{song_at // 60:02d}:{song_at % 60:02d}.500Z",'
             'END-DATE="2026-12-22T00:09:00.000Z",X-TITLE="A, b",X-ARTIST="C"',
             '#EXT-X-RC-METADATA-CHANGED:STARTED-AT="2026-12-22T00:09:00.000Z",EPOCH=1,X-TITLE="On air"']
    for i in range(count):
        at = i * 6 + (30 if gap_at is not None and i >= gap_at else 0)
        lines += [f"#EXT-X-PROGRAM-DATE-TIME:2026-12-22T00:{at // 60:02d}:{at % 60:02d}.000+0000",
                  "#EXTINF:6.000,", f"a-{i}.ts"]
    return "\n".join(lines)


class PlaylistTests(unittest.TestCase):
    def test_segments_and_song_starts_share_the_clock(self):
        segments, songs = mt.parse_playlist(playlist(20, 60), URL)
        self.assertEqual(len(segments), 20)
        self.assertEqual(segments[1].start - segments[0].start, 6)
        self.assertEqual(segments[0].url, "https://hls.example/hls/a/a-0.ts")
        # The song on air is left out: its start is cut to the second.
        self.assertEqual([s - segments[0].start for s in songs], [60.5])

    def test_around_covers_the_search_on_both_sides(self):
        segments, (song,) = mt.parse_playlist(playlist(20, 60), URL)
        near = mt.around(segments, song)
        self.assertLessEqual(near[0].start, song - mt.AUDIO_SECONDS)
        self.assertGreaterEqual(near[-1].start + 6, song + mt.AUDIO_SECONDS)

    def test_a_gap_or_the_playlists_end_drops_the_song(self):
        for text in (playlist(20, 60, gap_at=9), playlist(20, 10), playlist(12, 60)):
            segments, (song,) = mt.parse_playlist(text, URL)
            self.assertEqual(mt.around(segments, song), [])


@unittest.skipIf(np is None, "needs numpy")
class ShiftTests(unittest.TestCase):
    def song_change(self, at: float, before: float, after: float):
        """Two chords with vibrating overtones, 0.6 s of near silence between them, over 60 s that start
        30 s before the published start; the second one starts `at` s from it."""
        t = np.arange(60 * mt.SAMPLE_RATE) / mt.SAMPLE_RATE - 30
        noise = np.random.default_rng(int(before)).normal(0, 0.003, len(t))
        chord = lambda hz: sum(np.sin(2 * np.pi * hz * k * t) / k for k in (1, 1.26, 1.5, 2))  # noqa: E731
        sound = np.where(t < at, chord(before), chord(after)) * 0.2
        return np.where((t > at - 0.6) & (t < at), 0, sound) + noise

    def curves(self, shifts):
        return [mt.change_curve(self.song_change(at, 220 + 7 * i, 330 + 11 * i), -30) for i, at in enumerate(shifts)]

    def test_titles_early_are_a_positive_shift(self):
        result = mt.shift_of("a", self.curves([8.4] * 6))
        self.assertAlmostEqual(result.shift, 8.4, delta=0.6)
        self.assertTrue(result.sure)

    def test_titles_late_are_a_negative_shift(self):
        self.assertAlmostEqual(mt.shift_of("a", self.curves([-9.5] * 6)).shift, -9.5, delta=0.6)

    def test_one_odd_song_does_not_move_it(self):
        result = mt.shift_of("a", self.curves([3, 3, -15, 3, 3, 3]))
        self.assertAlmostEqual(result.shift, 3, delta=0.6)
        self.assertEqual(result.agree, 0.83)

    def test_songs_that_disagree_or_are_few_are_unsure(self):
        self.assertFalse(mt.shift_of("a", self.curves([-15, -9, -3, 4, 10, 16])).sure)
        self.assertFalse(mt.shift_of("a", self.curves([3, 3, 3])).sure)

    def test_silence_or_too_little_audio_gives_no_curve(self):
        self.assertIsNone(mt.change_curve(np.zeros(60 * mt.SAMPLE_RATE), -30))
        self.assertIsNone(mt.change_curve(np.ones(5 * mt.SAMPLE_RATE), -30))
        self.assertIsNone(mt.shift_of("a", []).shift)


if __name__ == "__main__":
    unittest.main()
