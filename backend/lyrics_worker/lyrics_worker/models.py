"""The models, over HTTP, where the GPU is (lyrics_models; README.md#models):

- the model server (MODELS_URL) separates the vocals and times the lines;
- an OpenAI-compatible transcription server (ASR_URL) writes down what is sung: vLLM on an NVIDIA
  GPU, the model server itself (MLX) on an Apple Silicon Mac.

The worker sends lossless audio: FLAC at 44.1 kHz stereo for the separation, WAV at 16 kHz mono for
the speech models. Chromaprint fingerprints the recording here (fingerprint.py).
"""
import base64
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import requests

from . import audio, fingerprint
from .backend import redacted

# Separating a long song on a busy CPU takes minutes; a GPU takes seconds.
TIMEOUT_SECONDS = 1800


class ModelsUnavailable(Exception):
    """No answer from a model server (stopped, restarting, loading): not the song's fault."""


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str      # ro or en: the language it was transcribed in
    # (start, end, word) as heard, when the transcription gives word times (TIMING=words).
    words: tuple = ()


@dataclass(frozen=True)
class TimedLine:
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class Alignment:
    lines: list[TimedLine]
    score: float


class OpenRouterSpeech:
    """Transcription by a model OpenRouter serves (ASR_PROVIDER=openrouter): it hears the whole mix.
    With `words`, each word comes with its time (word_timing.py times the lyrics by them)."""

    def __init__(self, model: str, words: bool = False):
        self.model, self.words = model, words

    def transcribe(self, source: Path, language: str) -> Transcript:
        from . import openrouter
        speech = audio.speech_mp3(source, source.with_name(f'{source.stem}-speech.mp3'))
        try:
            answer = openrouter.post('/audio/transcriptions', {
                'model': self.model, 'language': language,
                'input_audio': {'data': base64.b64encode(speech.read_bytes()).decode(), 'format': 'mp3'},
                **({'response_format': 'verbose_json', 'timestamp_granularities': ['word']} if self.words else {}),
            }, timeout=TIMEOUT_SECONDS)
        except openrouter.Unavailable as error:
            raise ModelsUnavailable(str(error)) from None
        words = tuple((float(w['start']), float(w['end']), str(w['word'])) for w in answer.get('words') or []
                      if w.get('start') is not None and w.get('end') is not None and w.get('word'))
        return Transcript((answer.get('text') or '').strip(), language, words)


class RemoteModels:
    """What the pipeline asks of the models (pipeline.Pipeline's `models`). With `speech`, the
    transcription comes from OpenRouter, from the whole mix (`hears_the_mix`)."""

    def __init__(self, models_url: str, asr_url: str, asr_model: str, speech: Optional[OpenRouterSpeech] = None):
        self.models_url, self.asr_url, self.asr_model = models_url.rstrip('/'), asr_url.rstrip('/'), asr_model
        self.speech = speech

    @property
    def hears_the_mix(self) -> bool:
        return self.speech is not None

    def vocals(self, source: Path, folder: Path) -> Path:
        mix = audio.convert(source, folder / 'mix.flac', rate=audio.MUSIC_RATE, channels=2)
        vocals = folder / 'vocals.flac'
        vocals.write_bytes(self._post(f'{self.models_url}/vocals', mix).content)
        return vocals

    def transcribe(self, wav: Path, context: str, language: str) -> Transcript:
        if self.speech:
            return self.speech.transcribe(wav, language)
        fields = {'model': self.asr_model, 'language': language, 'prompt': context, 'response_format': 'json',
                  'temperature': '0'}
        answer = self._post(f'{self.asr_url}/audio/transcriptions', self._speech(wav), fields).json()
        return Transcript(answer['text'].strip(), language)

    def align(self, lines: list[str], wav: Path, language: str) -> Optional[Alignment]:
        fields = {'lines': json.dumps(lines, ensure_ascii=False), 'language': language}
        answer = self._post(f'{self.models_url}/align', self._speech(wav), fields).json()
        if answer['lines'] is None:
            return None
        return Alignment([TimedLine(span['start'], span['end'], line)
                          for line, span in zip(lines, answer['lines']) if span], answer['score'])

    @staticmethod
    def fingerprint(path: Path) -> dict:
        return fingerprint.of_file(path)

    @staticmethod
    def _speech(source: Path) -> Path:
        """16 kHz mono, as the speech models hear: made once per recording."""
        speech = source.with_name(f'{source.stem}-16k.wav')
        return speech if speech.exists() else audio.convert(source, speech)

    @staticmethod
    def _post(url: str, path: Path, fields: Optional[dict] = None) -> requests.Response:
        try:
            with path.open('rb') as file:
                response = requests.post(url, files={'file': (path.name, file)}, data=fields or {},
                                         timeout=TIMEOUT_SECONDS)
        except requests.ConnectionError as error:
            raise ModelsUnavailable(redacted(f'{url}: {error}')) from None
        if response.status_code in (502, 503, 504):
            raise ModelsUnavailable(f'{url}: HTTP {response.status_code}')
        if not response.ok:
            raise RuntimeError(f'{url}: HTTP {response.status_code}: {response.text[:500]}')
        return response


def check(models_url: Optional[str], asr_url: Optional[str]) -> list[str]:
    """What each server says it holds (None: not used, as the transcription server when OpenRouter
    transcribes, or the model server when lines are timed by heard words); raises ModelsUnavailable
    when one does not answer."""
    answers = []
    urls = ([f'{models_url.rstrip("/")}/health'] if models_url else []) + ([f'{asr_url.rstrip("/")}/models'] if asr_url else [])
    for url in urls:
        try:
            response = requests.get(url, timeout=10)
            response.raise_for_status()
        except requests.RequestException as error:
            raise ModelsUnavailable(redacted(f'{url}: {error}')) from None
        answers.append(f'{url}: {response.text[:300]}')
    return answers
