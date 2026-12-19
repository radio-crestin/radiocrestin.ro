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
    BACKEND_URL LYRICS_WORKER_API_KEY WORKER_NAME IDLE_SECONDS WORK_DIR
    SONGS_IN_FLIGHT SEARCH_CONCURRENCY DOWNLOAD_CONCURRENCY LLM_CONCURRENCY TRANSCRIPTION_CONCURRENCY CPU_JOBS
    LYRICS_LANGUAGES ASR_MODEL ASR_SPEED
    LLM_PROVIDER LLM_MODEL PICK_MODEL COPY_MODEL ARRANGE_MODEL TIDY_MODEL DESCRIBE_MODEL LABEL_MODEL LLM_REASONING
    ANTHROPIC_API_KEY GEMINI_API_KEY GOOGLE_API_KEY OPENROUTER_API_KEY
    MIN_MATCH_CONFIDENCE LYRICS_MATCH_THRESHOLD LYRICS_MISMATCH_THRESHOLD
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

# ":floor": the cheapest provider, flex tiers included: half Gemini's price, no slower (README.md#the-models).
DEFAULT_LLM_MODELS = {'anthropic': 'claude-haiku-5-5', 'gemini': 'gemini-3.8-flash',
                      'openrouter': 'google/gemini-3.8-flash:floor'}
# Through OpenRouter each job has the cheapest model that did it as well as the best (llm.JOBS): GLM 5.3 Flash
# picks uploads, copies and arranges lyrics; Gemini, best at Romanian and able to hear, writes and describes.
JOB_MODELS = {'pick': 'z-ai/glm-5.3-flash:floor', 'copy': 'z-ai/glm-5.3-flash:floor',
              'arrange': 'z-ai/glm-5.3-flash:floor', 'label': 'z-ai/glm-5.3-flash:floor'}
# The transcription model OpenRouter serves, with word times: the most accurate of those tried on
# sung Romanian and English, and the fastest (README.md#transcription).
DEFAULT_ASR_MODEL = 'microsoft/mai-transcribe-2.5'
LANGUAGE_NAMES = {'ro': 'Romanian', 'en': 'English'}


def _int(name: str, default: int, minimum: int = 1) -> int:
    value = int(os.environ.get(name, default))
    if value < minimum:
        raise ValueError(f'{name} must be at least {minimum}')
    return value


def _float(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


def _speed(value: str) -> float:
    speed = float(value)
    if not 1.0 <= speed <= 2.0:   # ffmpeg's atempo takes 0.5-2 in one pass; past 2x, words go missing
        raise ValueError('ASR_SPEED must be between 1 and 2')
    return speed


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
    # Songs being transcribed at once (OpenRouter).
    transcription_concurrency: int = 4
    cpu_jobs: int = 2
    idle_seconds: float = 60.0
    asr_model: str = ''
    # The recording is sent this many times faster: the transcription bills by the second sent. 1.5x was as
    # accurate as 1x on the study's songs; 2x a little worse; 2.5x clearly (README.md#transcription).
    asr_speed: float = 1.5
    languages: tuple[str, ...] = ('ro',)
    llm_provider: str = 'openrouter'
    llm_model: str = ''
    # Each job's own model (llm.JOBS; JOB_MODELS through OpenRouter, else llm_model): `describe_model` hears a
    # clip of each song (song_details.py), so it must take audio.
    pick_model: str = ''
    copy_model: str = ''
    arrange_model: str = ''
    tidy_model: str = ''
    describe_model: str = ''
    label_model: str = ''
    # How much the models think before answering (OpenRouter's reasoning effort): none, minimal, low, ...
    llm_reasoning: str = 'low'
    # The AI check must be at least this sure that a YouTube video is the song.
    min_match_confidence: float = 0.7
    # Lyrics this alike to what is sung (text.similarity) match the recording, and are timed on it;
    # under the second, they are not the song and are not shown; between, the transcript cannot tell.
    # Against MAI-Transcribe's transcripts a song's own lyrics score 0.78-0.99, another song's at most
    # 0.157 (text.similarity).
    lyrics_match_threshold: float = 0.4
    lyrics_mismatch_threshold: float = 0.2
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

    def job_model_name(self, job: str) -> str:
        """The job's own setting, else LLM_MODEL when set, else the job's default."""
        default = JOB_MODELS.get(job) if self.llm_provider == 'openrouter' and not self.llm_model else None
        return getattr(self, f'{job}_model') or default or self.llm_model_name

    @property
    def asr_model_name(self) -> str:
        return self.asr_model or DEFAULT_ASR_MODEL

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
        provider = os.environ.get('LLM_PROVIDER', 'openrouter').strip().lower()
        if provider not in DEFAULT_LLM_MODELS:
            raise ValueError(f'LLM_PROVIDER must be one of {", ".join(DEFAULT_LLM_MODELS)}')
        if not os.environ.get('OPENROUTER_API_KEY'):
            raise ValueError('OPENROUTER_API_KEY is required: OpenRouter transcribes the songs')
        return cls(
            backend_url=backend_url,
            worker_key=worker_key,
            worker_name=os.environ.get('WORKER_NAME') or socket.gethostname()[:64],
            songs_in_flight=_int('SONGS_IN_FLIGHT', 6),
            search_concurrency=_int('SEARCH_CONCURRENCY', 4),
            download_concurrency=_int('DOWNLOAD_CONCURRENCY', 2),
            llm_concurrency=_int('LLM_CONCURRENCY', 4),
            transcription_concurrency=_int('TRANSCRIPTION_CONCURRENCY', 4),
            cpu_jobs=_int('CPU_JOBS', 2),
            idle_seconds=_float('IDLE_SECONDS', 60.0),
            asr_model=os.environ.get('ASR_MODEL') or cls.asr_model,
            languages=languages,
            llm_provider=provider,
            llm_model=os.environ.get('LLM_MODEL', ''),
            **{f'{job}_model': os.environ.get(f'{job.upper()}_MODEL', '')
               for job in ('pick', 'copy', 'arrange', 'tidy', 'describe', 'label')},
            llm_reasoning=os.environ.get('LLM_REASONING', 'low').strip().lower(),
            asr_speed=_speed(os.environ.get('ASR_SPEED', '1.5')),
            min_match_confidence=_float('MIN_MATCH_CONFIDENCE', 0.7),
            lyrics_match_threshold=_float('LYRICS_MATCH_THRESHOLD', 0.4),
            lyrics_mismatch_threshold=_float('LYRICS_MISMATCH_THRESHOLD', 0.2),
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
