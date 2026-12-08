"""The worker's settings, from the environment (the README lists them)."""
import os
import socket
from dataclasses import dataclass
from pathlib import Path

# The backend's settings file, which holds the worker's too (backend/.env.example).
BACKEND_ENV = Path(__file__).resolve().parents[2] / '.env'
# All the worker reads from its environment: its settings, and its model's key (the SDKs read those).
# Only these come from backend/.env, which also holds the backend's own secrets (database, storage),
# and only these reach the container (docker-compose.yaml): the worker runs YouTube's code (yt-dlp).
WORKER_SETTINGS = frozenset('''
    BACKEND_URL LYRICS_WORKER_API_KEY WORKER_NAME IDLE_SECONDS WORK_DIR MODELS_URL ASR_URL
    SONGS_IN_FLIGHT SEARCH_CONCURRENCY DOWNLOAD_CONCURRENCY LLM_CONCURRENCY GPU_JOBS CPU_JOBS
    LYRICS_LANGUAGES ASR_PROVIDER ASR_MODEL SEPARATE_VOCALS TIMING
    LLM_PROVIDER LLM_MODEL ANTHROPIC_API_KEY GEMINI_API_KEY GOOGLE_API_KEY OPENROUTER_API_KEY
    MIN_MATCH_CONFIDENCE LYRICS_MATCH_THRESHOLD LYRICS_MISMATCH_THRESHOLD MIN_ALIGNMENT_SCORE
    LRCLIB_PUBLISH LRCLIB_APP_ID LRCLIB_API_KEY
    YOUTUBE_COOKIES YOUTUBE_PROXY YOUTUBE_POT_PROVIDER_URL YOUTUBE_PAUSE_SECONDS
    BLOCKED_PAUSE_SECONDS BLOCKED_PAUSE_MAX_SECONDS
'''.split())


def load_env_file(path: Path = BACKEND_ENV) -> None:
    """The worker's settings (WORKER_SETTINGS) from a .env file into the environment, under those
    already set; an empty one is not set (`ANTHROPIC_API_KEY=` must not hide the SDK's other
    credentials). Nothing without the file: in Docker, docker-compose.yaml passes them."""
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        name, _, value = line.strip().partition('=')
        name, value = name.strip(), value.strip().strip('"').strip("'")
        if name in WORKER_SETTINGS and value:
            os.environ.setdefault(name, value)

DEFAULT_LLM_MODELS = {'anthropic': 'claude-haiku-5-5', 'gemini': 'gemini-3.8-flash',
                      'openrouter': 'google/gemini-3.8-flash'}
# local: the OpenAI-compatible server at ASR_URL (vLLM, or the model server on a Mac).
# openrouter: a model OpenRouter serves; MAI-Transcribe 2.5 hears the whole mix better than Qwen3-ASR
# hears the separated vocals: ours made from it get 14% of words wrong against 25% (README: Transcription).
DEFAULT_ASR_MODELS = {'local': 'Qwen/Qwen3-ASR-1.7B', 'openrouter': 'microsoft/mai-transcribe-2.5'}
LANGUAGE_NAMES = {'ro': 'Romanian', 'en': 'English'}


def _int(name: str, default: int, minimum: int = 1) -> int:
    value = int(os.environ.get(name, default))
    if value < minimum:
        raise ValueError(f'{name} must be at least {minimum}')
    return value


def _float(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


def _bool(name: str, default: bool) -> bool:
    return os.environ.get(name, '1' if default else '0').strip().lower() in ('1', 'true', 'yes', 'on')


@dataclass(frozen=True)
class Settings:
    backend_url: str
    worker_key: str
    worker_name: str
    # How many songs are in the works at once, and how many each stage takes at a time.
    songs_in_flight: int = 6
    search_concurrency: int = 4
    download_concurrency: int = 2
    llm_concurrency: int = 4
    # Model calls at once (the model servers queue the rest).
    gpu_jobs: int = 1
    cpu_jobs: int = 2
    idle_seconds: float = 60.0
    # The model server (vocals, line timing) and the OpenAI-compatible transcription API (vLLM, or
    # the model server on a Mac): docker-compose.yaml's nvidia services by default.
    models_url: str = 'http://models:8790'
    asr_url: str = 'http://asr:8000/v1'
    asr_provider: str = 'local'
    asr_model: str = ''
    # align: lines aligned on the (separated) recording by the model server's GPU. words: by the words
    # the transcription API heard, with their times (word_timing.py): no GPU, ASR_PROVIDER=openrouter.
    timing: str = 'align'
    languages: tuple[str, ...] = ('ro',)
    separate_vocals: bool = True
    llm_provider: str = 'anthropic'
    llm_model: str = ''
    # The AI check must be at least this sure that a YouTube video is the song.
    min_match_confidence: float = 0.7
    # Lyrics this alike to what is sung (text.similarity) match the recording, and are timed on it;
    # under the second, they are not the song and are not shown; between, the transcript cannot tell.
    lyrics_match_threshold: float = 0.15
    lyrics_mismatch_threshold: float = 0.07
    # Lines aligned on the recording with a mean log-probability per letter under this are not
    # trusted for timing.
    min_alignment_score: float = -4.0
    lrclib_publish: bool = True
    lrclib_app_id: str = ''
    lrclib_api_key: str = ''
    youtube_cookies: str = ''
    youtube_proxy: str = ''
    youtube_pot_provider_url: str = ''
    youtube_pause_seconds: float = 5.0
    # After YouTube refuses us: no YouTube for this long, doubling up to the maximum.
    blocked_pause_seconds: float = 15 * 60
    blocked_pause_max_seconds: float = 4 * 3600
    work_dir: str = '/tmp/lyrics-worker'

    @property
    def language_names(self) -> set[str]:
        return {LANGUAGE_NAMES[code] for code in self.languages}

    @property
    def llm_model_name(self) -> str:
        return self.llm_model or DEFAULT_LLM_MODELS[self.llm_provider]

    @property
    def asr_model_name(self) -> str:
        return self.asr_model or DEFAULT_ASR_MODELS[self.asr_provider]

    @classmethod
    def from_env(cls, need_backend: bool = True) -> 'Settings':
        backend_url = os.environ.get('BACKEND_URL', '').rstrip('/')
        worker_key = os.environ.get('LYRICS_WORKER_API_KEY', '')
        if need_backend and (not backend_url or not worker_key):
            raise ValueError('BACKEND_URL and LYRICS_WORKER_API_KEY are required')
        languages = tuple(code.strip() for code in os.environ.get('LYRICS_LANGUAGES', 'ro').split(',') if code.strip())
        unknown = [code for code in languages if code not in LANGUAGE_NAMES]
        if unknown or not languages:
            raise ValueError(f'LYRICS_LANGUAGES: use {", ".join(LANGUAGE_NAMES)} (got {unknown or "none"})')
        provider = os.environ.get('LLM_PROVIDER', 'anthropic').strip().lower()
        if provider not in DEFAULT_LLM_MODELS:
            raise ValueError(f'LLM_PROVIDER must be one of {", ".join(DEFAULT_LLM_MODELS)}')
        asr_provider = os.environ.get('ASR_PROVIDER', 'local').strip().lower()
        if asr_provider not in DEFAULT_ASR_MODELS:
            raise ValueError(f'ASR_PROVIDER must be one of {", ".join(DEFAULT_ASR_MODELS)}')
        timing = os.environ.get('TIMING', 'align').strip().lower()
        if timing not in ('align', 'words'):
            raise ValueError('TIMING must be align or words')
        if timing == 'words' and asr_provider != 'openrouter':
            raise ValueError('TIMING=words needs ASR_PROVIDER=openrouter: the words heard come with their times')
        if 'openrouter' in (provider, asr_provider) and not os.environ.get('OPENROUTER_API_KEY'):
            raise ValueError('OPENROUTER_API_KEY is required with LLM_PROVIDER or ASR_PROVIDER openrouter')
        return cls(
            backend_url=backend_url,
            worker_key=worker_key,
            worker_name=os.environ.get('WORKER_NAME') or socket.gethostname()[:64],
            songs_in_flight=_int('SONGS_IN_FLIGHT', 6),
            search_concurrency=_int('SEARCH_CONCURRENCY', 4),
            download_concurrency=_int('DOWNLOAD_CONCURRENCY', 2),
            llm_concurrency=_int('LLM_CONCURRENCY', 4),
            gpu_jobs=_int('GPU_JOBS', 1),
            cpu_jobs=_int('CPU_JOBS', 2),
            idle_seconds=_float('IDLE_SECONDS', 60.0),
            models_url=os.environ.get('MODELS_URL') or cls.models_url,
            asr_url=os.environ.get('ASR_URL') or cls.asr_url,
            asr_provider=asr_provider,
            timing=timing,
            asr_model=os.environ.get('ASR_MODEL') or cls.asr_model,
            languages=languages,
            separate_vocals=_bool('SEPARATE_VOCALS', True),
            llm_provider=provider,
            llm_model=os.environ.get('LLM_MODEL', ''),
            min_match_confidence=_float('MIN_MATCH_CONFIDENCE', 0.7),
            lyrics_match_threshold=_float('LYRICS_MATCH_THRESHOLD', 0.15),
            lyrics_mismatch_threshold=_float('LYRICS_MISMATCH_THRESHOLD', 0.07),
            min_alignment_score=_float('MIN_ALIGNMENT_SCORE', -4.0),
            lrclib_publish=_bool('LRCLIB_PUBLISH', True),
            lrclib_app_id=os.environ.get('LRCLIB_APP_ID', ''),
            lrclib_api_key=os.environ.get('LRCLIB_API_KEY', ''),
            youtube_cookies=os.environ.get('YOUTUBE_COOKIES', ''),
            youtube_proxy=os.environ.get('YOUTUBE_PROXY', ''),
            youtube_pot_provider_url=os.environ.get('YOUTUBE_POT_PROVIDER_URL', ''),
            youtube_pause_seconds=_float('YOUTUBE_PAUSE_SECONDS', 5.0),
            blocked_pause_seconds=_float('BLOCKED_PAUSE_SECONDS', 15 * 60),
            blocked_pause_max_seconds=_float('BLOCKED_PAUSE_MAX_SECONDS', 4 * 3600),
            work_dir=os.environ.get('WORK_DIR', '/tmp/lyrics-worker'),
        )
