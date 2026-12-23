"""supervisor.sh: ffmpeg_loop keeps the real exit code, backs off
2 → 20 s and resets after a stable run; supervise restarts helpers; SIGTERM
stops a loop together with its child; spawn_ffmpeg wires the relay and the
log filter. Runs the real shell functions with start_ffmpeg / backoff_sleep
/ report_event (and ffmpeg itself) stubbed."""

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_input_relay import PATTERN, Source  # noqa: E402

SCRIPTS = Path(__file__).resolve().parent.parent / "live_streaming" / "scripts"
SUPERVISOR = SCRIPTS / "supervisor.sh"

# Records each backoff instead of sleeping; ends the script after `limit`.
STUBS = """
set -euo pipefail
. "{supervisor}"
sleeps=0
# Fake clock: stubs advance CLOCK instead of taking real time.
CLOCK=0
now_s() {{ echo "$CLOCK"; }}
report_event() {{ echo "event $*"; }}
backoff_sleep() {{
    echo "sleep $1"
    sleeps=$((sleeps + 1))
    if [ "$sleeps" -ge {limit} ]; then exit 0; fi
}}
"""


def run_bash(script, limit=6, timeout=30):
    return subprocess.run(
        ["bash", "-c", STUBS.format(supervisor=SUPERVISOR, limit=limit)
         + script],
        capture_output=True, text=True, timeout=timeout, check=True,
    ).stdout


def sleeps(out):
    return [int(line.split()[1]) for line in out.splitlines()
            if line.startswith("sleep ")]


class FfmpegLoopTests(unittest.TestCase):
    def test_real_exit_code_and_backoff(self):
        out = run_bash("""
FFMPEG_STABLE_RUN=1000
start_ffmpeg() { (exit 3) & FFMPEG_PID=$!; }
ffmpeg_loop
""")
        self.assertEqual(sleeps(out), [2, 4, 8, 16, 20, 20])
        self.assertRegex(out, r"ffmpeg exited \(code=3, ran=0s, "
                              r"restart_count=1\); retrying in 2s")
        self.assertIn("event ffmpeg_exit --prop exit_code=3", out)

    def test_backoff_resets_after_a_stable_run(self):
        out = run_bash("""
FFMPEG_STABLE_RUN=1
runs=0
start_ffmpeg() {
    runs=$((runs + 1))
    # Run 4 lasts FFMPEG_STABLE_RUN seconds of fake time; the others none.
    if [ "$runs" -eq 4 ]; then CLOCK=$((CLOCK + 1)); (exit 0) &
    else (exit 1) & fi
    FFMPEG_PID=$!
}
ffmpeg_loop
""", limit=5)
        self.assertEqual(sleeps(out), [2, 4, 8, 2, 4])
        self.assertIn("code=0", out)

    def test_term_stops_the_loop_and_ffmpeg(self):
        with tempfile.TemporaryDirectory() as tmp:
            pid_file = Path(tmp) / "ffmpeg.pid"
            proc = subprocess.Popen(["bash", "-c", f"""
set -euo pipefail
. "{SUPERVISOR}"
report_event() {{ :; }}
start_ffmpeg() {{ sleep 30 & FFMPEG_PID=$!; echo $FFMPEG_PID > "{pid_file}"; }}
ffmpeg_loop
"""])
            child = _wait_for_pid(pid_file)
            proc.send_signal(signal.SIGTERM)
            self.assertEqual(proc.wait(timeout=5), 0)
            _assert_exits(self, child)

    def test_relay_exit_code_and_fallback_are_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = run_bash(f"""
FFMPEG_STABLE_RUN=1000
FFMPEG_INPUT_RECONNECT=relay
RELAY_UNSUPPORTED_FLAG="{tmp}/unsupported"
start_ffmpeg() {{
    FFMPEG_INPUT_MODE=$(ffmpeg_input_mode)
    if [ "$FFMPEG_INPUT_MODE" = relay ]; then
        (echo "a playlist (audio/x-mpegurl)" > "$RELAY_UNSUPPORTED_FLAG"
         exit 3) &
        RELAY_PID=$!
    fi
    (sleep 0.2; exit 183) &
    FFMPEG_PID=$!
}}
ffmpeg_loop
""", limit=3)
        self.assertRegex(out, r"ffmpeg exited \(code=183, relay=3, "
                              r"ran=[01]s, restart_count=1\)")
        self.assertRegex(out, r"event ffmpeg_exit --prop exit_code=183 .*"
                              r"--prop input_mode=relay "
                              r"--prop relay_exit_code=3\n")
        self.assertRegex(out, r"ffmpeg exited \(code=183, ran=[01]s, "
                              r"restart_count=2\)")
        self.assertRegex(out, r"restart_count=2 .*"
                              r"--prop input_mode=inprocess\n")
        # Once, by the run that left the flag.
        self.assertEqual(out.count("event relay_unsupported "), 1)
        self.assertIn("event relay_unsupported "
                      "--prop reason=a playlist (audio/x-mpegurl)\n", out)

    def test_term_stops_the_relay_so_ffmpeg_can_end(self):
        # ffmpeg waiting on a silent pipe ignores SIGTERM until its input
        # ends; here it waits for the relay process itself.
        with tempfile.TemporaryDirectory() as tmp:
            relay_file = Path(tmp) / "relay.pid"
            ffmpeg_file = Path(tmp) / "ffmpeg.pid"
            proc = subprocess.Popen(["bash", "-c", f"""
set -euo pipefail
. "{SUPERVISOR}"
report_event() {{ :; }}
start_ffmpeg() {{
    sleep 30 &
    RELAY_PID=$!
    echo $RELAY_PID > "{relay_file}"
    (trap '' TERM
     while kill -0 "$RELAY_PID" 2>/dev/null; do sleep 0.1; done) &
    FFMPEG_PID=$!
    echo $FFMPEG_PID > "{ffmpeg_file}"
}}
ffmpeg_loop
"""])
            ffmpeg = _wait_for_pid(ffmpeg_file)
            relay = _wait_for_pid(relay_file)
            proc.send_signal(signal.SIGTERM)
            try:
                self.assertEqual(proc.wait(timeout=5), 0)
            finally:
                _assert_exits(self, relay)
                _assert_exits(self, ffmpeg)
                proc.kill()


# Stands in for ffmpeg -loglevel level+verbose: reading a URL, its http input
# prints the title; reading the relay's pipe, it keeps 50 000 bytes of it.
FAKE_FFMPEG = """#!/bin/sh
echo "[hls @ 0x2] [info] Opening 'x.ts' for writing" >&2
echo "[mpegts @ 0x3] [warning] frame size not set" >&2
if [ "$2" = pipe:0 ]; then
    head -c 50000 > "$FAKE_INPUT"
else
    echo "[https @ 0x1] [verbose] Metadata update for StreamTitle: A - One" >&2
fi
"""


class SpawnFfmpegTests(unittest.TestCase):
    """ffmpeg's log goes through ffmpeg_log.py, which publishes the titles
    ffmpeg prints and ends with it; in relay mode input_relay.py feeds
    ffmpeg and publishes the titles."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        bin_dir = self.dir / "bin"
        bin_dir.mkdir()
        (bin_dir / "python3").symlink_to(sys.executable)
        (bin_dir / "ffmpeg").write_text(FAKE_FFMPEG)
        (bin_dir / "ffmpeg").chmod(0o755)
        self.env = {
            k: v for k, v in os.environ.items()
            if k.lower() not in ("http_proxy", "https_proxy", "no_proxy")}
        self.env.update(PATH=f"{bin_dir}:{os.environ['PATH']}",
                        SCRIPTS_DIR=str(SCRIPTS),
                        AUDIO_TITLE_FILE=str(self.dir / "audio_title.json"),
                        FAKE_INPUT=str(self.dir / "input"))

    def spawn(self, mode, url):
        # The shell lives on, as ffmpeg_loop does: ffmpeg_log.py must end
        # with ffmpeg, not with the shell (one left per run would pile up).
        return subprocess.run(["bash", "-c", f"""
set -euo pipefail
. "{SUPERVISOR}"
STREAM_URL="{url}"
spawn_ffmpeg {mode} -i {"pipe:0" if mode == "relay" else url}
code=0; wait "$FFMPEG_PID" || code=$?; echo "ffmpeg=$code"
if [ -n "$RELAY_PID" ]; then code=0; wait "$RELAY_PID" || code=$?; echo "relay=$code"; fi
for _ in $(seq 50); do
    pgrep -f "$SCRIPTS_DIR/ffmpeg_log.py" > /dev/null || break
    sleep 0.1
done
pgrep -f "$SCRIPTS_DIR/ffmpeg_log.py" > /dev/null && echo "ffmpeg_log.py still runs"
exit 0
"""], capture_output=True, text=True, timeout=15, env=self.env)

    def title(self):
        return json.loads((self.dir / "audio_title.json").read_text())

    def test_titles_from_ffmpeg_and_its_warnings(self):
        out = self.spawn("inprocess", "http://127.0.0.1:9/radio.mp3")
        self.assertEqual(out.stdout, "ffmpeg=0\n")
        self.assertEqual(out.stderr, "[mpegts @ 0x3] frame size not set\n")
        self.assertEqual((self.title()["raw"], self.title()["source"]),
                         ("A - One", "ffmpeg"))

    def test_relay_feeds_ffmpeg_audio_and_publishes_titles(self):
        src = Source(icy_metaint=4000, title="B - Two")
        self.addCleanup(src.close)
        out = self.spawn("relay", src.url)
        self.assertEqual(out.stdout, "ffmpeg=0\nrelay=0\n")
        self.assertIn("[mpegts @ 0x3] frame size not set\n", out.stderr)
        self.assertEqual((self.title()["raw"], self.title()["source"]),
                         ("B - Two", "relay"))
        audio = (self.dir / "input").read_bytes()
        start = PATTERN.find(audio[:64])
        self.assertEqual(audio, PATTERN[start:start + 50_000],
                         "the metadata blocks reached ffmpeg")


class SuperviseTests(unittest.TestCase):
    def test_helper_is_restarted_with_its_exit_code(self):
        out = run_bash("""
FFMPEG_STABLE_RUN=1000
supervise rewriter sh -c 'exit 7'
""", limit=3)
        self.assertEqual(sleeps(out), [2, 4, 8])
        self.assertIn("supervise: rewriter exited (code=7, ran=0s); "
                      "restarting in 2s", out)
        self.assertIn("event helper_exit --prop helper=rewriter "
                      "--prop exit_code=7", out)

    def test_term_stops_supervise_and_its_helper(self):
        with tempfile.TemporaryDirectory() as tmp:
            pid_file = Path(tmp) / "helper.pid"
            proc = subprocess.Popen(["bash", "-c", f"""
set -euo pipefail
. "{SUPERVISOR}"
report_event() {{ :; }}
supervise sleeper sh -c 'echo $$ > "{pid_file}"; exec sleep 30'
"""])
            child = _wait_for_pid(pid_file)
            proc.send_signal(signal.SIGTERM)
            self.assertEqual(proc.wait(timeout=5), 0)
            _assert_exits(self, child)


class ShellSyntaxTests(unittest.TestCase):
    def test_scripts_parse(self):
        for name in ("entrypoint.sh", "supervisor.sh"):
            subprocess.run(["bash", "-n", str(SCRIPTS / name)], check=True)
        subprocess.run(["sh", "-n", str(SCRIPTS / "cleanup.sh")], check=True)

    def test_next_retry_delay(self):
        out = subprocess.run(
            ["bash", "-c", f'. "{SUPERVISOR}"; next_retry_delay 8 20; '
                           f'next_retry_delay 16 20'],
            capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual(out, ["16", "20"])


class FfmpegInputModeTests(unittest.TestCase):
    def mode(self, reconnect, flag):
        env = {**os.environ, "RELAY_UNSUPPORTED_FLAG": str(flag)}
        if reconnect is None:
            env.pop("FFMPEG_INPUT_RECONNECT", None)
        else:
            env["FFMPEG_INPUT_RECONNECT"] = reconnect
        return subprocess.run(
            ["bash", "-c", f'. "{SUPERVISOR}"; ffmpeg_input_mode'],
            capture_output=True, text=True, check=True, env=env).stdout.strip()

    def test_relay_until_the_relay_cannot_read_the_upstream(self):
        with tempfile.TemporaryDirectory() as tmp:
            flag = Path(tmp) / "unsupported"
            self.assertEqual(self.mode("relay", flag), "relay")
            flag.write_text("a playlist (application/vnd.apple.mpegurl)\n")
            self.assertEqual(self.mode("relay", flag), "inprocess")
            self.assertEqual(self.mode("restart", flag), "restart")
            self.assertEqual(self.mode(None, flag), "inprocess")


def _wait_for_pid(path, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if path.exists() and path.read_text().strip():
            return int(path.read_text())
        time.sleep(0.05)
    raise AssertionError(f"{path} never written")


def _assert_exits(test, pid, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.05)
    os.kill(pid, signal.SIGKILL)
    test.fail(f"child {pid} survived SIGTERM of its supervisor")


if __name__ == "__main__":
    unittest.main()
