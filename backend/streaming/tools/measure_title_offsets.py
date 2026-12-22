"""Measure how far each station's published song starts are from its audio.

Each pod's dvr.m3u8 holds the past hour: the audio on the clock the apps play by
(PROGRAM-DATE-TIME) and every song's published start (DATERANGE). Around each
start, this finds where the audio changes from one song to the next: the sound
(32 bands) and the harmony (12 pitch classes) of the 8 s before and after differ
most, at a dip in the level. One song alone can mislead (a crossfade, a quiet
intro, a jingle), so the curves of all the station's songs are averaged, lined
up on their published starts; what they share is the station's shift.

  uv run --with numpy tools/measure_title_offsets.py                 # the past hour
  uv run --with numpy tools/measure_title_offsets.py --hours 3 --only rve-bucuresti
  uv run --with numpy tools/measure_title_offsets.py --json shifts.json

"shift" is the audible start minus the published one: positive, the title shows
before its song. Correct it in the admin (station, "ID3 Metadata Delay Offset"):

  new offset = current offset - shift

"sure" needs MIN_SONGS songs, AGREE_SHARE of them within AGREE_SECONDS of the
shift. Leave a station that isn't, or one under MIN_SHIFT: the method is good to
about a second. A station whose offset is set from its audio (services/
station_metadata_delay.py in the API) needs no correction by hand; this checks it.

Needs ffmpeg on PATH, and numpy.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime

STATIONS_URL = "https://api.radiocrestin.ro/v1/graphql?" + urllib.parse.urlencode(
    {"query": "{ stations { slug hls_stream_url } }"})
SAMPLE_RATE = 11025
HOP = SAMPLE_RATE // 10          # a curve point every 0.1 s
WINDOW = 2048
SIDE_FRAMES = 80                 # 8 s compared on each side of a point
SEARCH_SECONDS = 20              # a shift is looked for this far from the published start
AUDIO_SECONDS = SEARCH_SECONDS + 10
MIN_SONGS = 6
AGREE_SECONDS = 2.0
# Measured over two hours of 54 stations: every station above this gave the same shift (within 1.5 s)
# in both halves; the ones that moved had half their songs or fewer agree.
AGREE_SHARE = 0.6
MIN_SHIFT = 1.0
# A pass reads the whole DVR hour; the next starts before its first songs leave it.
PASS_SECONDS = 3300


@dataclass
class Segment:
    start: float
    seconds: float
    url: str


@dataclass
class Shift:
    slug: str
    songs: int = 0
    shift: float | None = None
    agree: float = 0.0           # share of the songs within AGREE_SECONDS of the shift
    each: list[float] = field(default_factory=list)
    error: str = ""

    @property
    def sure(self) -> bool:
        return self.songs >= MIN_SONGS and self.agree >= AGREE_SHARE


def _epoch(iso: str) -> float:
    return datetime.fromisoformat(re.sub(r"(Z|\+0000)$", "+00:00", iso)).timestamp()


def parse_playlist(text: str, url: str) -> tuple[list[Segment], list[float]]:
    """The segments on their clock, and the published song starts."""
    segments, start, seconds = [], None, 0.0
    for line in text.splitlines():
        if line.startswith("#EXTINF:"):
            seconds = float(line[8:].split(",")[0])
        elif line.startswith("#EXT-X-PROGRAM-DATE-TIME:"):
            start = _epoch(line.split(":", 1)[1].strip())
        elif line and not line.startswith("#") and start is not None:
            segments.append(Segment(start, seconds, urllib.parse.urljoin(url, line)))
            start += seconds
    # The song on air has no DATERANGE yet, and its own tag is cut to the second: the next pass has it.
    songs = [_epoch(m) for m in re.findall(r'#EXT-X-DATERANGE:.*?START-DATE="([^"]+)"', text)]
    return segments, songs


def around(segments: list[Segment], start: float) -> list[Segment]:
    """The segments AUDIO_SECONDS around `start`; none when a gap or the playlist's end cuts them."""
    near = [s for s in segments if s.start + s.seconds > start - AUDIO_SECONDS and s.start < start + AUDIO_SECONDS]
    whole = near and near[0].start <= start - AUDIO_SECONDS and \
        near[-1].start + near[-1].seconds >= start + AUDIO_SECONDS and \
        all(abs(b.start - a.start - a.seconds) < 0.5 for a, b in zip(near, near[1:]))
    return near if whole else []


def change_curve(audio, audio_start: float):
    """How much the audio changes at each 0.1 s, SEARCH_SECONDS around 0. `audio_start`: where its
    first sample is from the published start."""
    import numpy as np

    count = (len(audio) - WINDOW) // HOP
    if count < 4 * SIDE_FRAMES:
        return None
    frames = np.lib.stride_tricks.sliding_window_view(audio, WINDOW)[::HOP][:count] * np.hanning(WINDOW)
    power = np.abs(np.fft.rfft(frames, axis=1)) ** 2
    total = power.sum(1)
    if total.max() <= 0:
        return None
    edges = np.geomspace(4, WINDOW // 2, 33).astype(int)
    bands = np.stack([power[:, a:max(b, a + 1)].sum(1) for a, b in zip(edges, edges[1:])], 1)
    hz = np.fft.rfftfreq(WINDOW, 1 / SAMPLE_RATE)
    tonal = (hz > 80) & (hz < 2500)
    pitch = np.round(12 * np.log2(hz[tonal] / 440)).astype(int) % 12
    chroma = np.stack([power[:, tonal][:, pitch == p].sum(1) for p in range(12)], 1)
    chroma = np.sqrt(chroma / (chroma.sum(1, keepdims=True) + 1e-9))

    level = _smooth(10 * np.log10(total + total.max() * 1e-6), 3)
    dip = np.clip(np.median(level) - level, 0, 30)
    curve = _standard(_sides_differ(np.log10(bands + 1e-6 * bands.max()))) + \
        _standard(_sides_differ(chroma)) + _standard(dip)
    at = audio_start + (np.arange(count) * HOP + WINDOW / 2) / SAMPLE_RATE
    return np.interp(grid(), at, curve)


def grid():
    import numpy as np
    return np.arange(-SEARCH_SECONDS * 10, SEARCH_SECONDS * 10 + 1) / 10


def _sides_differ(features):
    import numpy as np
    sums = np.vstack([np.zeros(features.shape[1]), np.cumsum(features, 0)])
    out = np.zeros(len(features))
    i = np.arange(SIDE_FRAMES, len(features) - SIDE_FRAMES)
    before, after = sums[i] - sums[i - SIDE_FRAMES], sums[i + SIDE_FRAMES] - sums[i]
    out[i] = np.linalg.norm(after - before, axis=1) / SIDE_FRAMES
    return out


def _standard(x):
    import numpy as np
    return (x - np.median(x)) / (x.std() + 1e-9)


def _smooth(x, sigma: float):
    import numpy as np
    reach = np.arange(-int(4 * sigma), int(4 * sigma) + 1)
    kernel = np.exp(-(reach / sigma) ** 2 / 2)
    return np.convolve(np.pad(x, len(reach) // 2, mode="edge"), kernel / kernel.sum(), mode="valid")


def shift_of(slug: str, curves: list) -> Shift:
    """The shift the songs share: the peak of their average curve."""
    import numpy as np
    if not curves:
        return Shift(slug, error="no song start with its audio")
    each = [float(grid()[c.argmax()]) for c in curves]
    shift = float(grid()[np.mean([_smooth(c, 8) for c in curves], 0).argmax()])
    agree = sum(abs(x - shift) <= AGREE_SECONDS for x in each) / len(each)
    return Shift(slug, len(each), round(shift, 1), round(agree, 2), [round(x, 1) for x in each])


def _get(url: str) -> bytes:
    # The CDN refuses urllib's default User-Agent.
    request = urllib.request.Request(url, headers={"User-Agent": "radiocrestin-measure-title-offsets"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=30) as resp:
                return resp.read()
        except OSError as error:
            if attempt == 2 or getattr(error, "code", None) == 404:
                raise
            time.sleep(1 + attempt)
    raise AssertionError


def _curve(segments: list[Segment], start: float):
    import numpy as np
    with ThreadPoolExecutor(8) as pool:
        data = b"".join(pool.map(_get, [s.url for s in segments]))
    pcm = subprocess.run(["ffmpeg", "-v", "quiet", "-threads", "1", "-f", "mpegts", "-i", "-", "-ac", "1",
                          "-ar", str(SAMPLE_RATE), "-f", "f32le", "-"], input=data, capture_output=True).stdout
    return change_curve(np.frombuffer(pcm, "f4"), segments[0].start - start)


def measure(slug: str, hls_url: str, skip: set[float]) -> tuple[dict, str]:
    """{song start: curve} for the past hour's songs that aren't in `skip`, and what went wrong."""
    url = urllib.parse.urljoin(hls_url, "dvr.m3u8")
    try:
        segments, songs = parse_playlist(_get(url).decode(), url)
        near = {s: around(segments, s) for s in songs if s not in skip}
        curves = {s: _curve(n, s) for s, n in near.items() if n}
        return {s: c for s, c in curves.items() if c is not None}, ""
    except (OSError, ValueError) as error:
        return {}, str(error)[:80]


def print_table(results: list[Shift]) -> None:
    print(f"\n{'station':36} {'songs':>5} {'shift s':>8} {'agree':>6}  correction (new offset = current - shift)")
    for r in sorted(results, key=lambda r: (r.shift is None, not r.sure, r.shift or 0)):
        if r.shift is None:
            print(f"{r.slug:36} {r.error}")
            continue
        todo = "unsure" if not r.sure else "none" if abs(r.shift) < MIN_SHIFT else f"{-r.shift:+.1f} s"
        print(f"{r.slug:36} {r.songs:5} {r.shift:+8.1f} {r.agree:6.0%}  {todo}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--hours", type=int, default=1, help="read the DVR hour this many times, an hour apart")
    parser.add_argument("--only", default="", help="comma-separated station slugs")
    parser.add_argument("--json", help="also write the results to this file")
    parser.add_argument("--jobs", type=int, default=8, help="stations measured at once")
    args = parser.parse_args()

    only = set(filter(None, args.only.split(",")))
    stations = {s["slug"]: s["hls_stream_url"] for s in json.loads(_get(STATIONS_URL))["data"]["stations"]
                if s.get("hls_stream_url") and (not only or s["slug"] in only)}
    curves: dict[str, dict] = {slug: {} for slug in stations}
    errors: dict[str, str] = {}
    for hour in range(args.hours):
        started = time.monotonic()
        print(f"Pass {hour + 1} of {args.hours}: {len(stations)} stations...", file=sys.stderr, flush=True)
        with ProcessPoolExecutor(args.jobs) as pool:
            passes = {slug: pool.submit(measure, slug, url, set(curves[slug])) for slug, url in stations.items()}
            for slug, future in passes.items():
                found, errors[slug] = future.result()
                curves[slug].update(found)
        if hour + 1 < args.hours:
            time.sleep(max(0.0, PASS_SECONDS - (time.monotonic() - started)))

    results = []
    for slug, found in curves.items():
        result = shift_of(slug, list(found.values()))
        if not found and errors[slug]:
            result.error = errors[slug]
        results.append(result)
    print_table(results)
    if args.json:
        with open(args.json, "w") as f:
            json.dump([{**asdict(r), "sure": r.sure} for r in results], f, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
