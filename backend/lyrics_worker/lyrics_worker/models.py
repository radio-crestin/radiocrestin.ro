"""The GPU models, each loaded once on first use and used by one song at a time:

- vocals: Mel/BS-RoFormer source separation (python-audio-separator), so the speech models hear
  the singing without the band;
- transcription: Qwen3-ASR (sung Romanian and English, songs with music);
- line timing: MMS (facebook/mms-1b-all, a CTC model with a Romanian and an English adapter) and
  forced alignment (ctc.py): when each lyric line is sung in the recording.

On a CUDA GPU they run in bfloat16/float16; without one, on the CPU in float32 (slow, but they run).
"""
import logging
import shutil
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np

from . import audio, ctc, fingerprint
from .text import CEDILLAS

logger = logging.getLogger(__name__)

ASR_MODELS = {'cuda': 'Qwen/Qwen3-ASR-1.7B', 'cpu': 'Qwen/Qwen3-ASR-0.6B'}
MMS_LANGUAGES = {'ro': 'ron', 'en': 'eng'}
LANGUAGE_CODES = {'Romanian': 'ro', 'English': 'en'}
# The aligner reads this much audio at a time, with CONTEXT seconds on each side.
WINDOW_SECONDS = 30
CONTEXT_SECONDS = 1
FRAME_SECONDS = 0.02


def pick_device(setting: str) -> str:
    if setting != 'auto':
        return setting
    try:
        import torch
        return 'cuda' if torch.cuda.is_available() else 'cpu'
    except ImportError:
        return 'cpu'


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str      # ro, en, or '' when another or none

    @classmethod
    def of(cls, text: str, language_names: str) -> 'Transcript':
        first = (language_names or '').split(',')[0].strip()
        return cls(text.strip(), LANGUAGE_CODES.get(first, ''))


@dataclass(frozen=True)
class TimedLine:
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class Alignment:
    lines: list[TimedLine]
    score: float


class _Lazy:
    """Loads its model on first use; one caller at a time."""

    def __init__(self):
        self._lock = threading.Lock()
        self._model = None

    def _load(self):
        raise NotImplementedError

    def _get(self):
        if self._model is None:
            self._model = self._load()
        return self._model


class VocalSeparator(_Lazy):
    def __init__(self, model_filename: str, model_dir: str, output_dir: Path, device: str):
        super().__init__()
        self.model_filename, self.model_dir, self.output_dir, self.device = model_filename, model_dir, output_dir, device

    def _load(self):
        from audio_separator.separator import Separator
        self.output_dir.mkdir(parents=True, exist_ok=True)
        separator = Separator(model_file_dir=self.model_dir, output_dir=str(self.output_dir), output_format='WAV',
                              output_single_stem='Vocals', use_autocast=self.device == 'cuda')
        separator.load_model(model_filename=self.model_filename)
        return separator

    def vocals(self, source: Path, folder: Path) -> Path:
        """The vocals of `source`, as a WAV file in `folder`."""
        # The separator reads through libsndfile, which knows no m4a, webm or opus (YouTube's audio).
        mix = audio.to_wav(source, folder / 'mix.wav', rate=audio.MUSIC_RATE, channels=2)
        with self._lock:
            outputs = self._get().separate(str(mix), {'Vocals': f'vocals-{folder.name}'})
        path = Path(outputs[0])
        path = path if path.is_absolute() else self.output_dir / path
        return Path(shutil.move(str(path), str(folder / 'vocals.wav')))


class Transcriber(_Lazy):
    def __init__(self, model_name: str, device: str):
        super().__init__()
        self.model_name, self.device = model_name or ASR_MODELS[device], device

    def _load(self):
        import torch
        from qwen_asr import Qwen3ASRModel
        return Qwen3ASRModel.from_pretrained(
            self.model_name, dtype=torch.bfloat16 if self.device == 'cuda' else torch.float32,
            device_map='cuda:0' if self.device == 'cuda' else 'cpu',
            max_inference_batch_size=8, max_new_tokens=2048)

    def transcribe(self, wav: Path, context: str) -> Transcript:
        with self._lock:
            result = self._get().transcribe(audio=str(wav), context=context)[0]
        return Transcript.of(result.text, result.language)


class LineAligner(_Lazy):
    def __init__(self, model_name: str, device: str):
        super().__init__()
        self.model_name, self.device = model_name, device
        self._language = None

    def _load(self):
        from transformers import AutoProcessor, Wav2Vec2ForCTC
        processor = AutoProcessor.from_pretrained(self.model_name)
        model = Wav2Vec2ForCTC.from_pretrained(self.model_name).to(self.device).eval()
        if self.device == 'cuda':
            model = model.half()
        return processor, model

    def _use(self, language: str):
        processor, model = self._get()
        code = MMS_LANGUAGES[language]
        if self._language != code:
            processor.tokenizer.set_target_lang(code)
            model.load_adapter(code)
            self._language = code
        return processor, model

    def _log_probs(self, model, samples: np.ndarray) -> np.ndarray:
        import torch
        rate, window, context = audio.SPEECH_RATE, WINDOW_SECONDS * audio.SPEECH_RATE, CONTEXT_SECONDS * audio.SPEECH_RATE
        frame = round(FRAME_SECONDS * rate)
        parts = []
        for start in range(0, len(samples), window):
            lo, hi = max(0, start - context), min(len(samples), start + window + context)
            chunk = samples[lo:hi]
            chunk = (chunk - chunk.mean()) / (chunk.std() + 1e-7)
            inputs = torch.from_numpy(chunk).unsqueeze(0).to(self.device, dtype=next(model.parameters()).dtype)
            with torch.inference_mode():
                logits = model(inputs).logits[0].float()
            log_probs = torch.log_softmax(logits, dim=-1).cpu().numpy()
            first = (start - lo) // frame
            parts.append(log_probs[first:first + (min(start + window, len(samples)) - start) // frame])
        return np.concatenate(parts)

    def align(self, lines: list[str], wav: Path, language: str) -> Optional[Alignment]:
        """When each of `lines` is sung in `wav`; None when they cannot be aligned."""
        samples = audio.samples(wav)
        with self._lock:
            processor, model = self._use(language)
            log_probs = self._log_probs(model, samples)
        vocabulary = processor.tokenizer.get_vocab()
        delimiter = vocabulary.get(processor.tokenizer.word_delimiter_token or '|')
        tokens, line_spans = [], []
        for line in lines:
            first = len(tokens)
            for word in line.lower().translate(CEDILLAS).split():
                letters = [vocabulary[c] for c in word if c in vocabulary]
                if letters:
                    if tokens and delimiter is not None:
                        tokens.append(delimiter)
                    tokens += letters
            line_spans.append((first, len(tokens) - 1) if len(tokens) > first else None)
        path = ctc.align(log_probs, tokens, processor.tokenizer.pad_token_id)
        if path is None:
            return None
        timed = []
        for line, span in zip(lines, line_spans):
            if span is None:
                continue
            start = path.token_frames[span[0] + (1 if tokens[span[0]] == delimiter else 0)][0]
            end = path.token_frames[span[1]][1]
            timed.append(TimedLine(start * FRAME_SECONDS, (end + 1) * FRAME_SECONDS, line))
        return Alignment(timed, round(path.score, 3))


class AudioModels:
    """What the pipeline asks of the models (pipeline.Pipeline's `models`)."""

    def __init__(self, settings, device: str):
        self.separator = VocalSeparator(settings.separator_model, settings.model_dir,
                                        Path(settings.work_dir) / 'separated', device)
        self.transcriber = Transcriber(settings.asr_model, device)
        self.aligner = LineAligner(settings.align_model, device)

    def vocals(self, source: Path, folder: Path) -> Path:
        return self.separator.vocals(source, folder)

    def transcribe(self, wav: Path, context: str) -> Transcript:
        if wav.suffix.lower() != '.wav':
            wav = audio.to_wav(wav, wav.with_name('speech.wav'))
        return self.transcriber.transcribe(wav, context)

    def align(self, lines: list[str], wav: Path, language: str) -> Optional[Alignment]:
        return self.aligner.align(lines, wav, language)

    @staticmethod
    def fingerprint(path: Path) -> dict:
        return fingerprint.of_file(path)
