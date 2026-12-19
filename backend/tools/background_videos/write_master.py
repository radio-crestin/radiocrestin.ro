"""Writes master.m3u8 for the fireplace's HLS ladder, with each quality's real peak and average bitrate
(from its byte ranges) and its codec string. 1080p HEVC is listed first: players start there, then adapt.

Usage: python3 -I write_master.py <hls dir>
"""
import re
import sys
from pathlib import Path

# name, resolution, codec string (H.264 from ffmpeg; HEVC from hevc_codec_string.py)
QUALITIES = [
    ("1080p-hevc", "1920x1080", "hvc1.2.4.L120.B0"),
    ("2160p-hevc", "3840x2160", "hvc1.2.4.L150.B0"),
    ("720p-avc", "1280x720", "avc1.64001f"),
    ("1080p-avc", "1920x1080", "avc1.640028"),
]


def bitrates(playlist: Path) -> tuple[int, int]:
    """Peak and average bits per second over the playlist's segments (the init segment excluded)."""
    text = playlist.read_text()
    durations = [float(d) for d in re.findall(r"#EXTINF:([\d.]+),", text)]
    lengths = [int(n) for n in re.findall(r"#EXT-X-BYTERANGE:(\d+)@", text)]
    assert len(durations) == len(lengths), playlist
    # The last segment is a fraction of a second: its rate would overstate the peak.
    full = [(n, d) for n, d in zip(lengths, durations) if d >= 1]
    peak = max(n * 8 / d for n, d in full)
    average = sum(lengths) * 8 / sum(durations)
    return round(peak), round(average)


def main(folder: Path) -> None:
    lines = ["#EXTM3U", "#EXT-X-VERSION:7", "#EXT-X-INDEPENDENT-SEGMENTS"]
    for name, resolution, codecs in QUALITIES:
        peak, average = bitrates(folder / f"{name}.m3u8")
        lines.append(
            f'#EXT-X-STREAM-INF:BANDWIDTH={peak},AVERAGE-BANDWIDTH={average},CODECS="{codecs}",'
            f"RESOLUTION={resolution},FRAME-RATE=23.976,VIDEO-RANGE=SDR"
        )
        lines.append(f"{name}.m3u8")
        print(f"{name}: peak {peak / 1e6:.2f} Mbps, average {average / 1e6:.2f} Mbps")
    (folder / "master.m3u8").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
