"""
StreamTitles read on the connection that carries the audio we publish, for
metadata_monitor.

That connection is input_relay.py's (relay mode) or the transcoder ffmpeg's
own (its log goes through ffmpeg_log.py). Each writes the latest title it
read, with the moment it read it, to AUDIO_TITLE_FILE; metadata_monitor dates
the song by that moment. A stall on the connection delays the audio and the
title alike, so the two stay together. metadata_monitor's own connection
(kept for silence detection) drifted from the audio by every such stall:
4.5 s and 20.5 s on rve-hunedoara on 2026-12-11.

The file holds one entry, {"raw", "read_at", "source"}, replaced atomically.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

AUDIO_TITLE_FILE = Path(os.environ.get(
    "AUDIO_TITLE_FILE", "/data/metadata/audio_title.json"))


def publish(raw: str, read_at: float, source: str) -> None:
    """tmp + os.replace: a reader sees the old or the new entry, never a
    partial one."""
    tmp = AUDIO_TITLE_FILE.with_name(AUDIO_TITLE_FILE.name + ".tmp")
    with open(tmp, "w") as f:
        json.dump({"raw": raw, "read_at": read_at, "source": source}, f)
    os.replace(tmp, AUDIO_TITLE_FILE)


def latest() -> dict | None:
    """The latest title read on the audio connection, or None when it has
    given none (yet)."""
    try:
        with open(AUDIO_TITLE_FILE) as f:
            entry = json.load(f)
        raw, read_at = entry["raw"], float(entry["read_at"])
    except (OSError, ValueError, TypeError, KeyError):
        return None
    if not isinstance(raw, str) or not raw:
        return None
    return {"raw": raw, "read_at": read_at, "source": entry.get("source")}


class Announcer:
    """Publishes the titles one connection reads, each change once: a
    connection repeats the current title at every reconnect, and some
    servers in every metadata block."""

    def __init__(self, source: str):
        self.source = source
        self._last = None

    def title_read(self, raw: str | None, read_at: float | None = None):
        if not raw or raw == self._last:
            return
        try:
            publish(raw, time.time() if read_at is None else read_at,
                    self.source)
        except OSError as e:
            print(f"audio_titles: cannot write {AUDIO_TITLE_FILE}: {e}",
                  file=sys.stderr, flush=True)
            return
        self._last = raw
