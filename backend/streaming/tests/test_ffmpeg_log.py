"""ffmpeg_log: the transcoder's StreamTitles are published as ffmpeg prints
them, and the pod log keeps what -loglevel warning showed."""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "live_streaming" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import ffmpeg_log  # noqa: E402

# Lines of `ffmpeg -loglevel level+verbose` reading rve-hunedoara (9.0.2).
CONNECT = """\
[info] ffmpeg version 9.0.2 Copyright (c) 2000-2026 the FFmpeg developers
[tcp @ 0x7aa4800080] [verbose] Successfully connected to 127.0.0.1 port 3456
[https @ 0x7aa4c02f80] [verbose] Metadata update for StreamTitle: Alin Si Emima Timofte - Se Asterne
[info] Input #0, mp3, from 'https://stream.rvehunedoara.ro/rvehd.mp3':
[info]   Metadata:
[info]     icy-br          : 192
[info]     StreamTitle     : Alin Si Emima Timofte - Se Asterne
[aist#0:0/mp3 @ 0x7aa4c14300] [dec:mp3float @ 0x7aa5800280] [verbose] Starting thread...
[hls @ 0x7aa4400280] [warning] 'split_by_time' and 'independent_segments' cannot be enabled together.
[hls @ 0x7aa4400280] [info] Opening '/data/hls/aac/x-1.ts.tmp' for writing
[https @ 0x7aa4c02f80] [verbose] Metadata update for StreamTitle: Elim - Doamne Te laud
[https @ 0x7aa4c02f80] [warning] Will reconnect at 1835008 in 0 second(s), error=Operation timed out.
    Last message repeated 2 times
[mp3float @ 0x1] [error] Header missing
"""


class Titles:
    def __init__(self):
        self.read = []

    def title_read(self, raw):
        self.read.append(raw)


class FfmpegLogTests(unittest.TestCase):
    def run_log(self, text):
        titles, out = Titles(), io.StringIO()
        log = ffmpeg_log.FfmpegLog(titles, out)
        for line in text.splitlines():
            log.line(line)
        return titles.read, out.getvalue()

    def test_titles_are_read_from_updates_and_the_connect_dump(self):
        titles, _ = self.run_log(CONNECT)
        self.assertEqual(titles, [
            "Alin Si Emima Timofte - Se Asterne",
            "Alin Si Emima Timofte - Se Asterne",
            "Elim - Doamne Te laud"])

    def test_only_warnings_and_errors_reach_the_pod_log(self):
        _, out = self.run_log(CONNECT)
        self.assertEqual(out, (
            "[hls @ 0x7aa4400280] 'split_by_time' and 'independent_segments'"
            " cannot be enabled together.\n"
            "[https @ 0x7aa4c02f80] Will reconnect at 1835008 in 0 second(s),"
            " error=Operation timed out.\n"
            "    Last message repeated 2 times\n"
            "[mp3float @ 0x1] Header missing\n"))

    def test_an_untagged_line_belongs_to_the_message_before_it(self):
        _, out = self.run_log("[info] Opening\n    Last message repeated 3 times\n")
        self.assertEqual(out, "")

    def test_a_decoder_error_is_not_a_title(self):
        titles, _ = self.run_log(
            "[info]     StreamTitle     : ChannelElement 3.1 missing \n")
        self.assertEqual(titles, [])


class FfmpegLogProcessTests(unittest.TestCase):
    def test_publishes_titles_read_on_stdin(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "audio_title.json")
            title = "Corul - Cântări şi închinare"
            stdin = (CONNECT.encode()
                     + b"[info] size=1kB time=00:00:01\r"
                     + b"[https @ 0x1] [verbose] Metadata update for "
                       b"StreamTitle: " + title.encode("cp1250") + b"\n")
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS / "ffmpeg_log.py")],
                input=stdin, capture_output=True, timeout=10,
                env={**os.environ, "AUDIO_TITLE_FILE": path})
            self.assertEqual(proc.returncode, 0)
            with open(path) as f:
                entry = json.load(f)
        self.assertEqual((entry["raw"], entry["source"]), (title, "ffmpeg"))
        self.assertIn(b"Header missing", proc.stderr)
        self.assertNotIn(b"size=", proc.stderr)


if __name__ == "__main__":
    unittest.main()
