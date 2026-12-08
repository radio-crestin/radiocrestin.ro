"""Audio files through ffmpeg: what the models and Chromaprint read."""
import subprocess
from pathlib import Path

import numpy as np

SPEECH_RATE = 16000
# What the vocal separation model works at, in stereo.
MUSIC_RATE = 44100


def _ffmpeg(args: list[str], timeout: int = 600) -> bytes:
    result = subprocess.run(['ffmpeg', '-nostdin', '-loglevel', 'error', *args], capture_output=True,
                            timeout=timeout, check=False)
    if result.returncode != 0:
        raise RuntimeError(f'ffmpeg failed: {result.stderr.decode(errors="replace")[-500:]}')
    return result.stdout


def to_wav(source: Path, target: Path, rate: int = SPEECH_RATE, channels: int = 1) -> Path:
    _ffmpeg(['-y', '-i', str(source), '-ac', str(channels), '-ar', str(rate), str(target)])
    return target


def pcm16(source: Path, rate: int) -> bytes:
    """16-bit little-endian mono samples."""
    return _ffmpeg(['-i', str(source), '-ac', '1', '-ar', str(rate), '-f', 's16le', 'pipe:1'])


def samples(source: Path, rate: int = SPEECH_RATE) -> np.ndarray:
    """Mono float32 samples in [-1, 1]."""
    return np.frombuffer(_ffmpeg(['-i', str(source), '-ac', '1', '-ar', str(rate), '-f', 'f32le', 'pipe:1']),
                         dtype=np.float32)
