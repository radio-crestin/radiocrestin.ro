"""The model server: what the lyrics worker asks of the models, over HTTP.

    POST /vocals                     file (a song, WAV or FLAC)  -> the vocals, FLAC
    POST /align                      file (16 kHz mono WAV), lines (JSON list), language (ro, en)
                                     -> {"lines": [{"start", "end"} or null per line] or null, "score"}
    POST /v1/audio/transcriptions    OpenAI's transcription API, as vLLM serves it: file, model,
                                     language (ro, en), prompt (the context) -> {"text"}
    GET  /v1/models, /health

    python -m lyrics_models [--host 127.0.0.1] [--port 8790] [--device auto] [--transcription mlx]

Every model is loaded at start, so a server that answers /health is ready. No authentication: bind
it to the loopback (a Mac) or a private container network (docker-compose.yaml).
"""
import argparse
import json
import logging
import os
import shutil
import tempfile
from pathlib import Path
from typing import Annotated, Optional

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse

from .alignment import MMS_LANGUAGES, SAMPLE_RATE, LineAligner
from .separation import VocalSeparator
from .transcription import LANGUAGES, MlxTranscriber

logger = logging.getLogger('lyrics_models')

DEFAULT_MODEL_DIR = Path.home() / '.cache' / 'radio-crestin-lyrics'


class Models:
    """The models this server holds; transcription is None where vLLM serves it."""

    def __init__(self, separator: VocalSeparator, aligner: LineAligner, transcriber: Optional[MlxTranscriber],
                 device: str):
        self.separator, self.aligner, self.transcriber, self.device = separator, aligner, transcriber, device

    def load(self) -> None:
        for model in (self.separator, self.aligner, self.transcriber):
            if model is not None:
                model.load()

    def describe(self) -> dict:
        return {'device': self.device, 'separator': self.separator.model_filename,
                'aligner': self.aligner.model_name,
                'transcription': self.transcriber.model_name if self.transcriber else None}


def _save(upload: UploadFile, folder: Path, name: str) -> Path:
    path = folder / f'{name}{Path(upload.filename or "").suffix.lower() or ".wav"}'
    with path.open('wb') as target:
        shutil.copyfileobj(upload.file, target)
    return path


def _speech(path: Path):
    import soundfile
    samples, rate = soundfile.read(str(path), dtype='float32', always_2d=True)
    if rate != SAMPLE_RATE or samples.shape[1] != 1:
        raise HTTPException(400, f'Send {SAMPLE_RATE} Hz mono audio (got {rate} Hz, {samples.shape[1]} channels)')
    return samples[:, 0]


def create_app(models: Models) -> FastAPI:
    app = FastAPI(title='Lyrics models')

    def folder(background: BackgroundTasks) -> Path:
        path = Path(tempfile.mkdtemp(prefix='lyrics-models-'))
        background.add_task(shutil.rmtree, path, True)
        return path

    @app.get('/health')
    def health() -> dict:
        return {'ready': True, **models.describe()}

    @app.get('/v1/models')
    def list_models() -> dict:
        names = [models.transcriber.model_name] if models.transcriber else []
        return {'object': 'list', 'data': [{'id': name, 'object': 'model', 'owned_by': 'lyrics_models'} for name in names]}

    @app.post('/vocals')
    def vocals(file: Annotated[UploadFile, File()], background: BackgroundTasks) -> FileResponse:
        work = folder(background)
        path = models.separator.vocals(_save(file, work, 'mix'), work)
        return FileResponse(path, media_type='audio/flac', filename='vocals.flac')

    @app.post('/align')
    def align(file: Annotated[UploadFile, File()], lines: Annotated[str, Form()],
              language: Annotated[str, Form()], background: BackgroundTasks) -> dict:
        if language not in MMS_LANGUAGES:
            raise HTTPException(400, f'language: one of {", ".join(MMS_LANGUAGES)}')
        texts = json.loads(lines)
        if not isinstance(texts, list) or not all(isinstance(line, str) for line in texts):
            raise HTTPException(400, 'lines: a JSON list of strings')
        aligned = models.aligner.align(texts, _speech(_save(file, folder(background), 'speech')), language)
        if aligned is None:
            return {'lines': None, 'score': None}
        spans, score = aligned
        return {'lines': [span and {'start': span.start, 'end': span.end} for span in spans], 'score': score}

    @app.post('/v1/audio/transcriptions', response_model=None)
    def transcriptions(file: Annotated[UploadFile, File()], background: BackgroundTasks,
                       model: Annotated[str, Form()] = '', language: Annotated[str, Form()] = 'ro',
                       prompt: Annotated[str, Form()] = '',
                       response_format: Annotated[str, Form()] = 'json') -> dict | PlainTextResponse:
        if models.transcriber is None:
            raise HTTPException(404, 'This server does not transcribe (vLLM does)')
        if language not in LANGUAGES:
            raise HTTPException(400, f'language: one of {", ".join(LANGUAGES)}')
        text = models.transcriber.transcribe(_save(file, folder(background), 'speech'), prompt, language)
        return PlainTextResponse(text) if response_format == 'text' else {'text': text}

    return app


def pick_device(setting: str) -> str:
    if setting != 'auto':
        return setting
    import torch
    if torch.cuda.is_available():
        return 'cuda'
    return 'mps' if torch.backends.mps.is_available() else 'cpu'


def main() -> None:
    parser = argparse.ArgumentParser(prog='lyrics_models', description=__doc__.split('\n')[0])
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8790)
    parser.add_argument('--device', default='auto', choices=['auto', 'cuda', 'mps', 'cpu'])
    parser.add_argument('--transcription', default='none', choices=['none', 'mlx'],
                        help='mlx: serve Qwen3-ASR on an Apple Silicon GPU (on NVIDIA, vLLM serves it)')
    parser.add_argument('--asr-model', default='Qwen/Qwen3-ASR-1.7B')
    parser.add_argument('--align-model', default='facebook/mms-1b-all')
    parser.add_argument('--separator-model', default='model_bs_roformer_ep_317_sdr_12.9755.ckpt')
    parser.add_argument('--model-dir', type=Path, default=Path(os.environ.get('MODEL_DIR', DEFAULT_MODEL_DIR)),
                        help='where the separation model is kept (Hugging Face models: HF_HOME)')
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s')
    device = pick_device(args.device)
    args.model_dir.mkdir(parents=True, exist_ok=True)
    models = Models(VocalSeparator(args.separator_model, args.model_dir, device),
                    LineAligner(args.align_model, device),
                    MlxTranscriber(args.asr_model) if args.transcription == 'mlx' else None, device)
    logger.info('Loading the models on %s', device)
    models.load()
    logger.info('Ready: %s', models.describe())
    import uvicorn
    uvicorn.run(create_app(models), host=args.host, port=args.port, log_level='warning')
