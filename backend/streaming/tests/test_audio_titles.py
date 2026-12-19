"""audio_titles: the latest title read on the audio connection, handed to
metadata_monitor through one file, each change once."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "live_streaming", "scripts",
))

import audio_titles  # noqa: E402


class AudioTitlesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "audio_title.json"
        patch = mock.patch.object(audio_titles, "AUDIO_TITLE_FILE", self.path)
        patch.start()
        self.addCleanup(patch.stop)

    def test_none_until_a_title_is_read(self):
        self.assertIsNone(audio_titles.latest())
        self.path.write_text("{not json")
        self.assertIsNone(audio_titles.latest())
        self.path.write_text('{"raw": "", "read_at": 1}')
        self.assertIsNone(audio_titles.latest())

    def test_each_change_is_published_once_with_its_read_time(self):
        announcer = audio_titles.Announcer("ffmpeg")
        announcer.title_read("A - One", 100.0)
        announcer.title_read("A - One", 150.0)  # a reconnect repeats it
        self.assertEqual(audio_titles.latest(), {
            "raw": "A - One", "read_at": 100.0, "source": "ffmpeg"})
        announcer.title_read(None, 160.0)  # an empty StreamTitle
        announcer.title_read("B - Two", 200.0)
        announcer.title_read("A - One", 300.0)  # a title may come back
        self.assertEqual(audio_titles.latest()["read_at"], 300.0)

    def test_a_failed_write_is_tried_again_at_the_next_read(self):
        announcer = audio_titles.Announcer("relay")
        with mock.patch.object(audio_titles, "publish",
                               side_effect=OSError("disk full")):
            announcer.title_read("A - One", 100.0)
        self.assertIsNone(audio_titles.latest())
        announcer.title_read("A - One", 101.0)
        self.assertEqual(audio_titles.latest()["read_at"], 101.0)


if __name__ == "__main__":
    unittest.main()
