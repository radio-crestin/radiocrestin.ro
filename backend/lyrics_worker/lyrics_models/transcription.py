"""What is sung, on an Apple Silicon Mac: Qwen3-ASR on MLX (mlx-qwen3-asr), on the Mac's GPU. On an
NVIDIA GPU vLLM serves the same model behind the same API (docker-compose.yaml's asr)."""
from pathlib import Path

from .lazy import Lazy

# The languages the worker asks for, by the ISO 639-1 codes vLLM's API takes.
LANGUAGES = {'ro': 'Romanian', 'en': 'English'}


class MlxTranscriber(Lazy):
    def __init__(self, model_name: str):
        super().__init__(own_thread=True)
        self.model_name = model_name

    def _load(self):
        from mlx_qwen3_asr import Session
        return Session(model=self.model_name)

    def transcribe(self, wav: Path, context: str, language: str) -> str:
        """`wav` in `language` (an ISO code), the model nudged towards `context`'s words. Left to find
        the language itself, Qwen3-ASR took sung Romanian for Chinese."""
        result = self.use(lambda session: session.transcribe(str(wav), language=LANGUAGES[language],
                                                             context=context or None))
        return result.text.strip()
