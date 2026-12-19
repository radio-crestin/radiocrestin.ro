"""Audio files through ffmpeg: what the model servers and Chromaprint read."""
import subprocess
from pathlib import Path

SPEECH_RATE = 16000
# What the vocal separation model works at, in stereo.
MUSIC_RATE = 44100


def _ffmpeg(args: list[str], timeout: int = 600) -> bytes:
    result = subprocess.run(['ffmpeg', '-nostdin', '-loglevel', 'error', *args], capture_output=True,
                            timeout=timeout, check=False)
    if result.returncode != 0:
        raise RuntimeError(f'ffmpeg failed: {result.stderr.decode(errors="replace")[-500:]}')
    return result.stdout


def convert(source: Path, target: Path, rate: int = SPEECH_RATE, channels: int = 1) -> Path:
    """`source` resampled into `target`, in the format its suffix names (.wav, .flac)."""
    _ffmpeg(['-y', '-i', str(source), '-ac', str(channels), '-ar', str(rate), str(target)])
    return target


def speech_mp3(source: Path, target: Path, speed: float = 1.0) -> Path:
    """`source` as a small mono MP3 (16 kHz, 48 kbit/s), `speed` times faster at the same pitch: what a
    transcription API is sent."""
    faster = ['-filter:a', f'atempo={speed}'] if speed != 1.0 else []
    _ffmpeg(['-y', '-i', str(source), '-vn', *faster, '-ac', '1', '-ar', str(SPEECH_RATE), '-b:a', '48k', str(target)])
    return target


def clip_mp3(source: Path, start: float, seconds: float) -> bytes:
    """`seconds` of `source` from `start`, as a small mono MP3: what the small model hears of a song."""
    return _ffmpeg(['-ss', f'{start:.1f}', '-t', f'{seconds:.1f}', '-i', str(source), '-vn', '-ac', '1',
                    '-ar', str(SPEECH_RATE), '-b:a', '48k', '-f', 'mp3', 'pipe:1'])


def pcm16(source: Path, rate: int) -> bytes:
    """16-bit little-endian mono samples."""
    return _ffmpeg(['-i', str(source), '-ac', '1', '-ar', str(rate), '-f', 's16le', 'pipe:1'])
