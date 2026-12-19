"""
Song metadata monitor — detects song changes via ICY metadata + silence detection.

1. ICY metadata (StreamTitle) — authoritative song info from the radio
   station, read on the connection that carries the audio we publish
   (input_relay.py or the transcoder ffmpeg's log, ffmpeg_log.py), which
   hand each title over with the moment they read it (audio_titles.py). A
   stall on that connection delays the audio and its titles alike; this
   monitor's own connection drifted from the audio by every such stall.
2. Silence detection — this monitor's own FFmpeg reads the stream, logs each
   silence of the source and how long it lasted; index.json carries the one
   in progress (`silent_since`), so health_server can report dead air (a
   source sending silence). The StreamTitles it reads are the song titles
   only while the audio connection has given none (no ICY on it).

Writes song history to a 15-minute file tree:
  /data/metadata/index.json              → current song + aggregated info
  /data/metadata/YYYY/MM/DD/HH-MM.json  → songs in that 15-minute window

This process is the only writer of index.json; every write is atomic
(tmp + rename), so readers (playlist_rewriter, scraper_engine) never see a
partial file. A restarted monitor (supervised restart, container restart
with the data volume kept) continues the song timeline from index.json:
the playlists it feeds continue across such restarts too.

A song's `started_at` is the wall-clock time its StreamTitle was read on the
audio connection, minus the station's `id3_metadata_delay_offset` (from
station.json, written by scraper_engine). That one value feeds index.json,
the playlist's EXT-X-DATERANGE / EXT-X-RC-METADATA-CHANGED and the API
history, so all of them describe the same instant. Song starts only move forward: a new song
starts at least MIN_SONG_SECONDS after the current one.

Runs as a background process alongside the main FFmpeg transcoder.
"""

import json
import math
import os
import re
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import audio_titles
import posthog_reporter
import song_titles

STREAM_URL = os.environ.get("STREAM_URL", "")
METADATA_DIR = Path("/data/metadata")
INDEX_PATH = METADATA_DIR / "index.json"
FFMPEG_STOP_TIMEOUT = 5  # seconds between SIGTERM and SIGKILL
# {"id3_metadata_delay_offset": float, "config_version": int}, written by
# scraper_engine from the station's Django config.
STATION_CONFIG_PATH = METADATA_DIR / "station.json"

# ffmpeg reports its progress (media time) this often, in seconds.
PROGRESS_PERIOD = 5
# The reader is considered stalled when the media time has not advanced for
# this long. -rw_timeout (10 s) normally ends a stalled read first; this
# also catches a connection that keeps reconnecting without data and a hung
# process. The extractor loop then starts a fresh ffmpeg.
READER_STALL_TIMEOUT = 30
WATCHDOG_INTERVAL = 5
INDEX_HEARTBEAT_INTERVAL = 10
# index.json lists every ended song whose range may still overlap a segment
# of dvr.m3u8: playlist_rewriter keeps segments for DVR_WINDOW_SECONDS +
# 300 s, and a published EXT-X-DATERANGE must stay while it maps to one
# (RFC 8216 4.4.5.1). A fixed song count would drop them early on stations
# that change songs often. The extra minute covers the rewriter's polling.
RECENT_SONGS_MAX_AGE = (
    int(os.environ.get("DVR_WINDOW_SECONDS", "3600")) + 300 + 60)
# Bounds memory on stations whose title changes absurdly often.
SONG_HISTORY_LIMIT = 200
# id3_metadata_delay_offset is documented as within ±30 s. The bound also
# dates a song at most 30 s before its detection, which leaves
# scraper_engine 15 s of Django's 45 s backdate limit to report it before
# Django would clamp the start and the API disagree with the playlist.
MAX_DELAY_OFFSET = 30.0
# A new song starts at least this long after the current one, even when a
# larger offset would date it earlier: durations stay positive and every
# song gets its own whole-second EPOCH.
MIN_SONG_SECONDS = 1.0
# How often the audio connection's latest title is looked at. The title is
# dated by when it was read there, not by when it is seen here.
AUDIO_TITLE_POLL = 0.25
# A restored current song is carried over only when the previous process
# was alive this recently. After a longer outage it ends when that process
# was last alive, instead of stretching over the whole gap.
RESTORE_MAX_GAP = 120

# `-progress` output is `key=value` lines (out_time_us=..., progress=...).
_PROGRESS_LINE = re.compile(r"^[a-z][a-z0-9_]*=")
_MEDIA_TIME = re.compile(r"^out_time_(?:us|ms)=(\d+)$")
# silencedetect reports a silence once the source has stayed below -40 dB
# for this long, and again when it sounds (or ends) with its length.
SILENCE_MIN_SECONDS = 1.5
_SILENCE_START = re.compile(r"silencedetect.*silence_start:")
_SILENCE_END = re.compile(r"silencedetect.*silence_duration:\s*([\d.]+)")

# Current song state
_current_song = {
    "title": "",
    "artist": "",
    "raw": "",
    "started_at": 0,
    "started_at_iso": "",
    # When its StreamTitle was read on the audio connection, before the delay offset: audio_signature
    # sends it, and Django measures the station's ICY delay against the song's audio
    # (services/audio_sync.py).
    "detected_at": None,
}
_song_history: list[dict] = []
_lock = threading.Lock()
# When the stream last delivered media (or a title); see READER_STALL_TIMEOUT.
_reader_alive_at = 0.0
# Wall-clock start of the silence the source is in; None while it sounds.
_silent_since: float | None = None
_current_proc: subprocess.Popen | None = None
# The out-of-range offset last logged, so a clamp is logged once per value.
_clamp_logged_offset: float | None = None
# Once the audio connection has given a title, it is the only title source.
_audio_titles_seen = False
# When the latest audio-connection title handled was read; one read before
# the previous process last wrote index.json was handled by it.
_audio_title_read_at = 0.0
# Titles come from two threads (this reader, the audio titles' follower).
_title_lock = threading.Lock()


def _parse_stream_title(raw: str) -> tuple[str, str]:
    """Parse 'Artist - Title' from ICY StreamTitle."""
    raw = raw.strip()
    if not raw:
        return "", ""
    # Common format: "Artist - Title"
    if " - " in raw:
        parts = raw.split(" - ", 1)
        return parts[0].strip(), parts[1].strip()
    return "", raw


def song_started_at(detected_at: float, delay_offset: float) -> float:
    """Wall-clock start of a song whose title was read at `detected_at`.

    Detection is 0.03-0.56 s after the audio change in steady state
    (measured). `delay_offset` is the station's id3_metadata_delay_offset:
    positive when its titles arrive late, so the song started earlier.
    """
    return detected_at - delay_offset


def clamp_delay_offset(offset: float) -> float:
    """The offset within ±MAX_DELAY_OFFSET; an out-of-range value is logged
    once."""
    global _clamp_logged_offset
    if not math.isfinite(offset):
        return 0.0
    clamped = max(-MAX_DELAY_OFFSET, min(MAX_DELAY_OFFSET, offset))
    if clamped != offset and offset != _clamp_logged_offset:
        _clamp_logged_offset = offset
        print(f"metadata: id3_metadata_delay_offset {offset:g}s is outside "
              f"±{MAX_DELAY_OFFSET:g}s, using {clamped:g}s", flush=True)
    return clamped


def _load_delay_offset() -> float:
    """The station's id3_metadata_delay_offset; 0 until scraper_engine has
    written station.json."""
    try:
        with open(STATION_CONFIG_PATH, "r") as f:
            data = json.load(f)
        offset = float(data.get("id3_metadata_delay_offset") or 0)
    except (FileNotFoundError, json.JSONDecodeError, TypeError, ValueError,
            AttributeError):
        return 0.0
    return clamp_delay_offset(offset)


def progress_media_time(line: str) -> int | None:
    """Media time in microseconds from an `out_time_us=` progress line."""
    m = _MEDIA_TIME.match(line)
    return int(m.group(1)) if m else None


def reader_stalled(now: float, alive_at: float) -> bool:
    return now - alive_at > READER_STALL_TIMEOUT


def _mark_alive() -> None:
    global _reader_alive_at
    _reader_alive_at = time.time()


def _write_json_atomic(path: Path, data, indent: int | None = None) -> None:
    """tmp + os.replace: a reader sees the old or the new file, never a
    partial one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w") as f:
        json.dump(data, f, indent=indent)
    os.replace(tmp, path)


def _get_slot_path(epoch: float) -> Path:
    """Get the 15-minute slot file path for a given epoch."""
    dt = datetime.fromtimestamp(epoch, tz=timezone.utc)
    minute_slot = (dt.minute // 15) * 15
    return (
        METADATA_DIR
        / dt.strftime("%Y")
        / dt.strftime("%m")
        / dt.strftime("%d")
        / f"{dt.strftime('%H')}-{minute_slot:02d}.json"
    )


def _load_slot(path: Path) -> list[dict]:
    try:
        with open(path, "r") as f:
            songs = json.load(f)
    except (OSError, ValueError):
        return []
    return songs if isinstance(songs, list) else []


def _save_slot(path: Path, songs: list[dict]):
    _write_json_atomic(path, songs, indent=1)


def _archive_song(song: dict) -> None:
    """Append an ended song to its 15-minute slot file."""
    path = _get_slot_path(song["started_at"])
    try:
        _save_slot(path, _load_slot(path) + [song])
    except (OSError, TypeError, ValueError) as e:
        print(f"metadata: slot write error: {e}", flush=True)


def _end_current_song(ended_at: float) -> dict | None:
    """Move the current song, if any, to the history and return it. The
    caller holds _lock and replaces _current_song in the same step."""
    if not (_current_song["raw"] and _current_song["started_at"] > 0):
        return None
    ended = _current_song.copy()
    ended["ended_at"] = ended_at
    ended["duration_seconds"] = round(ended_at - ended["started_at"])
    _song_history.append(ended)
    if len(_song_history) > SONG_HISTORY_LIMIT:
        _song_history[:] = _song_history[-SONG_HISTORY_LIMIT:]
    return ended


def recent_songs(history: list[dict], now: float) -> list[dict]:
    """The ended songs index.json lists, newest first: every one that ended
    less than RECENT_SONGS_MAX_AGE ago."""
    cutoff = now - RECENT_SONGS_MAX_AGE
    return [song for song in reversed(history)
            if song.get("ended_at", 0) > cutoff]


def _restore_state() -> None:
    """Continue the song timeline of index.json, if there is one.

    The monitor is index.json's only writer, so the file holds exactly the
    state the previous process had. Starting empty instead would remove
    every published EXT-X-DATERANGE while it is still mapped, and the
    connect-time re-announcement of the current title would be dated as a
    new song.

    After an outage longer than RESTORE_MAX_GAP the current song ends when
    the previous process was last alive: the audio after the gap is a new
    song instance, even when the station announces the same title.
    """
    global _audio_title_read_at
    try:
        with open(INDEX_PATH, "r") as f:
            data = json.load(f)
        current = data.get("current") or {}
        recent = data.get("recent") or []
        alive_at = float(data.get("monitor_alive_at")
                         or data.get("updated_at") or 0)
        _audio_title_read_at = float(data.get("updated_at") or 0)
    except (FileNotFoundError, json.JSONDecodeError, AttributeError,
            TypeError, ValueError):
        return
    if not isinstance(current, dict) or not isinstance(recent, list):
        return
    ended = [s for s in reversed(recent)
             if isinstance(s, dict) and s.get("started_at")]
    restored = bool(current.get("raw") and current.get("started_at"))
    outage_ended = None
    with _lock:
        _song_history[:] = ended[-SONG_HISTORY_LIMIT:]
        if restored:
            _current_song.update(current)
            if alive_at and time.time() - alive_at > RESTORE_MAX_GAP:
                outage_ended = _end_current_song(
                    max(alive_at, _current_song["started_at"]))
                _current_song.update(title="", artist="", raw="",
                                     started_at=0, started_at_iso="",
                                     detected_at=None)
    if outage_ended:
        _archive_song(outage_ended)
    carried = restored and not outage_ended
    print(f"metadata: restored {len(ended)} ended songs"
          f"{' and the current one' if carried else ''}"
          f"{' (ended at the outage)' if outage_ended else ''}"
          f" from {INDEX_PATH}", flush=True)


def _save_index():
    """Write index.json with current song and recent history.

    `monitor_alive_at` lets health_server tell a stalled monitor from a
    station that simply did not change songs; `silent_since` lets it tell a
    pause from dead air.
    """
    with _lock:
        now = time.time()
        data = {
            "current": _current_song.copy(),
            "recent": recent_songs(_song_history, now),
            "updated_at": now,
            "updated_at_iso": datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%S+0000"
            ),
            "monitor_alive_at": _reader_alive_at,
            "silent_since": _silent_since,
        }
    try:
        _write_json_atomic(INDEX_PATH, data, indent=1)
    except Exception as e:
        print(f"metadata: index write error: {e}", flush=True)


def _on_song_change(raw_title: str, epoch: float, detected_at: float | None = None,
                    source: str = ""):
    """Handle a song change event.

    The previous song ends and the new one becomes current in one step
    under the lock, before any file is written: a failed write (a full
    disk) can no longer leave the ended song in the history while it is
    still current, which appended it again at the next title.
    """
    artist, title = _parse_stream_title(raw_title)
    iso = datetime.fromtimestamp(epoch, tz=timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%S+0000"
    )

    song = {
        "title": title,
        "artist": artist,
        "raw": raw_title,
        "started_at": epoch,
        "started_at_iso": iso,
        "detected_at": detected_at,
    }

    with _lock:
        ended = _end_current_song(epoch)
        _current_song.update(song)
    if ended:
        _archive_song(ended)
    _save_index()
    read_by = f" (read by {source})" if source else ""
    print(f"metadata: song change: {artist} - {title}{read_by}", flush=True)


def _on_title(raw_title: str, detected_at: float, source: str = "") -> None:
    """A StreamTitle was read. Only a title different from the current
    song is a song change: ffmpeg re-announces the current title at every
    (re)connect, and dating it again would invent a song boundary."""
    with _title_lock:
        with _lock:
            current = _current_song["raw"]
            current_start = _current_song["started_at"]
        if raw_title == current:
            return
        started_at = song_started_at(detected_at, _load_delay_offset())
        if current:
            started_at = max(started_at, current_start + MIN_SONG_SECONDS)
        _on_song_change(raw_title, started_at, detected_at, source)


def _on_reader_title(raw_title: str, detected_at: float) -> None:
    """A StreamTitle read on this monitor's own connection: the song's
    title only while the audio connection has given none."""
    if not _audio_titles_seen:
        _on_title(raw_title, detected_at, "metadata_monitor")


def _audio_title_tick() -> None:
    """Take the audio connection's latest title, dated when it was read
    there, if it is one not handled yet."""
    global _audio_titles_seen, _audio_title_read_at
    entry = audio_titles.latest()
    if entry is None:
        return
    if not _audio_titles_seen:
        _audio_titles_seen = True
        print(f"metadata: titles come from the audio connection "
              f"({entry['source']}), no longer from this monitor's own",
              flush=True)
    if entry["read_at"] <= _audio_title_read_at:
        return
    _audio_title_read_at = entry["read_at"]
    _on_title(entry["raw"], entry["read_at"], entry["source"])


def _follow_audio_titles():
    while True:
        try:
            _audio_title_tick()
        except Exception as e:
            print(f"metadata: audio title error: {e}", flush=True)
        time.sleep(AUDIO_TITLE_POLL)


def _on_silence_start(detected_at: float) -> None:
    """The source went quiet SILENCE_MIN_SECONDS ago: a pause, or dead air.
    Not a song boundary: ICY metadata is the song change signal."""
    global _silent_since
    _silent_since = detected_at - SILENCE_MIN_SECONDS
    print(f"metadata: silence started at {_silent_since:.0f}", flush=True)


def _on_silence_end(duration: float) -> None:
    global _silent_since
    _silent_since = None
    print(f"metadata: silence ended after {duration:.1f}s", flush=True)


def _decode_line(raw: bytes) -> str:
    """Decode one FFmpeg stderr line.

    FFmpeg prints ICY StreamTitle bytes exactly as the station sends them,
    and many Romanian stations send Windows-1250 (ş, ţ, â, î), not UTF-8.
    Strict UTF-8 decoding raised mid-read and leaked the FFmpeg child.
    """
    return song_titles.decode(raw)


def _monitor_ffmpeg_output(proc):
    """Parse FFmpeg stderr for metadata changes and silence events."""
    last_media_us = -1
    for raw_line in proc.stderr:
        line = _decode_line(raw_line).strip()
        if not line:
            continue

        # Progress block: the heartbeat is media time advancing. ffmpeg
        # keeps printing progress while the source is stalled, with the
        # same out_time, so a line alone proves nothing.
        if _PROGRESS_LINE.match(line):
            media_us = progress_media_time(line)
            if media_us is not None and media_us > last_media_us:
                last_media_us = media_us
                _mark_alive()
            continue

        title = song_titles.title_from_ffmpeg_line(line)
        if title is not None:
            _mark_alive()
            _on_reader_title(title, time.time())
            continue

        if _SILENCE_START.search(line):
            _on_silence_start(time.time())
        elif (end := _SILENCE_END.search(line)):
            _on_silence_end(float(end.group(1)))


def _ffmpeg_command() -> list[str]:
    return [
        "ffmpeg",
        # Verbose logging required — at default "info" level, FFmpeg only
        # prints ICY StreamTitle at connect time.  Mid-stream ICY metadata
        # updates are only printed at "verbose" level as:
        #   [https @ 0x...] Metadata update for StreamTitle: Artist - Song
        # -nostats drops the \r status line; -progress reports the media
        # time on stderr every PROGRESS_PERIOD s for the heartbeat.
        "-nostats", "-loglevel", "verbose",
        "-progress", "pipe:2", "-stats_period", str(PROGRESS_PERIOD),
        # A stalled read fails after 10 s (µs) and reconnects instead of
        # hanging until the server resets the connection (or forever).
        "-rw_timeout", "10000000",
        "-reconnect", "1",
        "-reconnect_streamed", "1",
        "-reconnect_on_network_error", "1",
        "-reconnect_delay_max", "30",
        "-i", STREAM_URL,
        # Silence detection filter (low CPU)
        "-af", f"silencedetect=noise=-40dB:d={SILENCE_MIN_SECONDS}",
        # Null output — we only care about stderr metadata
        "-f", "null", "-",
    ]


def _stop_ffmpeg(proc):
    """Terminate, then kill, and always reap the FFmpeg child."""
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=FFMPEG_STOP_TIMEOUT)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    proc.stderr.close()


def _run_ffmpeg_once(cmd) -> int:
    """Run one FFmpeg reader until it exits or its output can't be parsed;
    returns its exit code.

    The child is stopped and reaped on every exit path, so a parse error
    can never leave an orphan behind (it used to: one leaked per retry).
    """
    global _current_proc, _silent_since
    # A new process gets the full stall timeout to connect.
    _mark_alive()
    # Its silencedetect starts afresh: a silence the last reader was in
    # ends with it, and is reported again once the new reader hears it.
    _silent_since = None
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    _current_proc = proc
    try:
        _monitor_ffmpeg_output(proc)
    finally:
        _stop_ffmpeg(proc)
    return proc.returncode


def _run_metadata_extractor():
    """Run a lightweight FFmpeg process to monitor stream metadata."""
    print(f"metadata: starting monitor for {STREAM_URL}", flush=True)

    while True:
        try:
            code = _run_ffmpeg_once(_ffmpeg_command())
            print(f"metadata: ffmpeg exited (code={code}), "
                  "restarting in 5s...", flush=True)
        except Exception as e:
            print(f"metadata: error: {e}", flush=True)
        time.sleep(5)


def _watchdog_tick(now: float) -> bool:
    """Kill the reader's ffmpeg when the stream stopped delivering media.
    Returns True when it did."""
    proc = _current_proc
    if proc is None or proc.poll() is not None:
        return False
    if not reader_stalled(now, _reader_alive_at):
        return False
    print(f"metadata: no media for {now - _reader_alive_at:.0f}s, "
          "restarting the reader", flush=True)
    posthog_reporter.capture_event("metadata_reader_stalled", {
        "stalled_s": round(now - _reader_alive_at, 1),
    })
    proc.kill()
    return True


def _watchdog():
    while True:
        time.sleep(WATCHDOG_INTERVAL)
        try:
            _watchdog_tick(time.time())
        except Exception as e:
            print(f"metadata: watchdog error: {e}", flush=True)


def _periodic_index_update():
    """Periodically refresh index.json even without song changes."""
    while True:
        _save_index()
        time.sleep(INDEX_HEARTBEAT_INTERVAL)


def main():
    if not STREAM_URL:
        print("metadata: STREAM_URL not set, exiting", flush=True)
        return

    METADATA_DIR.mkdir(parents=True, exist_ok=True)
    # Exit through `finally` on SIGTERM so the FFmpeg child is reaped too
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    # Before the heartbeat's first index.json write.
    _restore_state()
    _mark_alive()

    for target in (_periodic_index_update, _watchdog, _follow_audio_titles):
        threading.Thread(target=target, daemon=True).start()

    # Run the metadata extractor (blocks)
    _run_metadata_extractor()


if __name__ == "__main__":
    posthog_reporter.install_global_handler("metadata_monitor")
    main()
