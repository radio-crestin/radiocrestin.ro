"""
The transcoder ffmpeg's log (entrypoint.sh's start_ffmpeg), read on its
stderr.

ffmpeg runs at `-loglevel level+verbose`: only at verbose does its http
input print every StreamTitle it reads on the connection that carries the
audio ("[https @ 0x..] [verbose] Metadata update for StreamTitle: ..."; at
info, only the one at connect). This publishes each title the moment ffmpeg
prints it (audio_titles), so metadata_monitor dates a song where its audio
is, and prints what `-loglevel warning` printed: warnings and errors, without
their level tag. In relay mode ffmpeg reads a pipe and prints no titles;
input_relay.py publishes them.

ffmpeg ignores SIGPIPE: should this die, ffmpeg goes on without a log.

Usage: ffmpeg ... 2> >(python3 ffmpeg_log.py)
"""

import re
import sys

import audio_titles
import song_titles

# "[http @ 0x55..] [verbose] Metadata update ...": the contexts (none, one,
# or nested), then the level.
_LEVEL_TAG = re.compile(
    r"^((?:\[[^\[\]]+ @ [^\[\]]+\] )*)"
    r"\[(trace|debug|verbose|info|warning|error|fatal|panic)\] ")
SHOWN_LEVELS = ("warning", "error", "fatal", "panic")


def split_level(line: str) -> tuple[str | None, str]:
    """The line's level and the line without its level tag; (None, line)
    when it has none."""
    m = _LEVEL_TAG.match(line)
    if not m:
        return None, line
    return m.group(2), m.group(1) + line[m.end():]


class FfmpegLog:
    def __init__(self, announcer, out):
        self.announcer = announcer
        self.out = out
        # A line without a tag continues the message before it ("Last
        # message repeated", a message of several lines).
        self.level = None

    def line(self, line: str) -> None:
        level, text = split_level(line)
        self.level = level or self.level
        title = song_titles.title_from_ffmpeg_line(text)
        if title is not None:
            self.announcer.title_read(title)
        elif text and (self.level is None or self.level in SHOWN_LEVELS):
            print(text, file=self.out, flush=True)


def main() -> None:
    log = FfmpegLog(audio_titles.Announcer("ffmpeg"), sys.stderr)
    for raw in sys.stdin.buffer:
        # A progress line ends in "\r" (ffmpeg runs with -nostats).
        for part in raw.rstrip(b"\r\n").split(b"\r"):
            try:
                log.line(song_titles.decode(part))
            except Exception as e:  # keep reading: ffmpeg blocks on a full pipe
                print(f"ffmpeg_log: {type(e).__name__}: {e}",
                      file=sys.stderr, flush=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
