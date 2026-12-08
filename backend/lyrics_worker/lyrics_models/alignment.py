"""When each lyric line is sung: MMS (a CTC model with a Romanian and an English adapter) gives each
20 ms frame's letter probabilities, and forced alignment (ctc.py) finds the lines' letters in them,
in order. On CUDA in float16; on Metal (MPS) and the CPU in float32."""
from dataclasses import dataclass
from typing import Optional

import numpy as np

from . import ctc
from .lazy import Lazy

MMS_LANGUAGES = {'ro': 'ron', 'en': 'eng'}
SAMPLE_RATE = 16000
# The model reads this much audio at a time, with CONTEXT seconds on each side.
WINDOW_SECONDS = 30
CONTEXT_SECONDS = 1
FRAME_SECONDS = 0.02


@dataclass(frozen=True)
class Span:
    start: float
    end: float


class LineAligner(Lazy):
    def __init__(self, model_name: str, device: str):
        super().__init__()
        self.model_name, self.device = model_name, device
        self._language = None

    def _load(self):
        from transformers import AutoProcessor, Wav2Vec2ForCTC
        processor = AutoProcessor.from_pretrained(self.model_name)
        model = Wav2Vec2ForCTC.from_pretrained(self.model_name).to(self.device).eval()
        return processor, model.half() if self.device == 'cuda' else model

    def _use(self, language: str):
        processor, model = self.load()
        code = MMS_LANGUAGES[language]
        if self._language != code:
            processor.tokenizer.set_target_lang(code)
            model.load_adapter(code)
            self._language = code
        return processor, model

    def _log_probs(self, model, samples: np.ndarray) -> np.ndarray:
        import torch
        window, context = WINDOW_SECONDS * SAMPLE_RATE, CONTEXT_SECONDS * SAMPLE_RATE
        frame = round(FRAME_SECONDS * SAMPLE_RATE)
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

    def align(self, lines: list[str], samples: np.ndarray, language: str) -> Optional[tuple[list[Optional[Span]], float]]:
        """When each of `lines` is sung in `samples` (16 kHz mono): a span per line (None for a line
        with no letter the model knows) and the mean log-probability per letter; None when the lines
        cannot be aligned (audio too short for them)."""
        with self._lock:
            processor, model = self._use(language)
            log_probs = self._log_probs(model, samples)
        vocabulary = processor.tokenizer.get_vocab()
        delimiter = vocabulary.get(processor.tokenizer.word_delimiter_token or '|')
        tokens, line_tokens = [], []
        for line in lines:
            first = len(tokens)
            for word in line.lower().split():
                letters = [vocabulary[c] for c in word if c in vocabulary]
                if letters:
                    if tokens and delimiter is not None:
                        tokens.append(delimiter)
                    tokens += letters
            line_tokens.append((first, len(tokens) - 1) if len(tokens) > first else None)
        path = ctc.align(log_probs, tokens, processor.tokenizer.pad_token_id)
        if path is None:
            return None
        spans: list[Optional[Span]] = []
        for span in line_tokens:
            if span is None:
                spans.append(None)
                continue
            start = path.token_frames[span[0] + (1 if tokens[span[0]] == delimiter else 0)][0]
            end = path.token_frames[span[1]][1]
            spans.append(Span(round(start * FRAME_SECONDS, 3), round((end + 1) * FRAME_SECONDS, 3)))
        return spans, round(path.score, 3)
