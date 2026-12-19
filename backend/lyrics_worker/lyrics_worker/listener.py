"""What the worker hears of a recording, with no GPU of its own (README.md#transcription):

- its words, each with its time: the transcription model OpenRouter serves (ASR_MODEL, MAI-Transcribe 2.5
  by default), sent the whole mix as a small MP3 played ASR_SPEED times faster, as it bills by the second
  sent (1.5x: a third less, as accurate; README.md#transcription); word_timing.py times the lyrics by them;
- its fingerprint: Chromaprint, here on the CPU (fingerprint.py), for the stations' live lyrics sync.
"""
import base64
from dataclasses import dataclass
from pathlib import Path

from . import audio, fingerprint, openrouter

TIMEOUT_SECONDS = 600


class TranscriptionUnavailable(Exception):
    """OpenRouter out of credits, rate limited or down: not the song's fault."""


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str      # ro or en: the language it was transcribed in
    words: tuple = ()  # (start, end, word) as heard


class Listener:
    def __init__(self, model: str, speed: float = 1.0):
        self.model, self.speed = model, speed

    def transcribe(self, source: Path, language: str) -> Transcript:
        speech = audio.speech_mp3(source, source.with_name(f'{source.stem}-speech.mp3'), self.speed)
        try:
            answer = openrouter.post('/audio/transcriptions', {
                'model': self.model, 'language': language,
                'response_format': 'verbose_json', 'timestamp_granularities': ['word'],
                'input_audio': {'data': base64.b64encode(speech.read_bytes()).decode(), 'format': 'mp3'},
            }, timeout=TIMEOUT_SECONDS)
        except openrouter.Unavailable as error:
            raise TranscriptionUnavailable(str(error)) from None
        # Times in the recording's own seconds: the sped-up audio's times, scaled back.
        words = tuple((float(w['start']) * self.speed, float(w['end']) * self.speed, str(w['word']))
                      for w in answer.get('words') or []
                      if w.get('start') is not None and w.get('end') is not None and w.get('word'))
        return Transcript((answer.get('text') or '').strip(), language, words)

    @staticmethod
    def fingerprint(path: Path) -> dict:
        return fingerprint.of_file(path)


def check() -> str:
    """What OpenRouter says of the key (its credit left); raises TranscriptionUnavailable when it does
    not answer and RuntimeError when it refuses the key."""
    try:
        key = openrouter.get('/key', timeout=30).get('data') or {}
    except openrouter.Unavailable as error:
        raise TranscriptionUnavailable(str(error)) from None
    left = key.get('limit_remaining')
    return f"key {key.get('label', '?')}, {'no limit' if left is None else f'${left:.2f} left'}"
