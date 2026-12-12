"""Runs the worker.

    python -m lyrics_worker          claim songs and process up to SONGS_IN_FLIGHT at once
    python -m lyrics_worker check    the OpenRouter key, one YouTube search and one download

When YouTube refuses the worker, every song in the works goes back to the queue untouched and no
song is claimed for BLOCKED_PAUSE_SECONDS, doubling at each refusal up to BLOCKED_PAUSE_MAX_SECONDS;
a song processed normally resets the pause. When the transcription is unavailable (OpenRouter out of
credits, rate limited or down), the song goes back to the queue untouched too, and no song is claimed
for TRANSCRIPTION_PAUSE_SECONDS. SIGTERM stops claiming
and lets the songs in the works finish (or their leases end in 30 minutes).
"""
import argparse
import logging
import signal
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .backend import Backend, BackendError
from .config import Settings, load_env_file
from .church_hub import ChurchHub
from .llm import JOBS, Questions, language_model
from .lrclib import Lrclib
from .listener import Listener, TranscriptionUnavailable
from .listener import check as check_transcription
from .pipeline import Pipeline
from .youtube import YouTube, YouTubeBlocked

logger = logging.getLogger('lyrics_worker')

# A query any working connection finds on YouTube Music.
CHECK_SONG = ('Cât de mare ești', 'Corul Elim')
# OpenRouter out of credits, rate limited or down: claim again after this long.
TRANSCRIPTION_PAUSE_SECONDS = 60.0


class Runner:
    def __init__(self, settings: Settings, backend: Backend, pipeline: Pipeline):
        self.settings, self.backend, self.pipeline = settings, backend, pipeline
        self.stopping = threading.Event()
        self._lock = threading.Lock()
        self._in_flight = 0
        self._paused_until = 0.0
        self._transcription_back_at = 0.0
        self._pause = settings.blocked_pause_seconds
        pipeline.on_blocked = self.blocked
        pipeline.on_transcription_down = self.transcription_down
        pipeline.paused = self.paused

    def paused(self) -> bool:
        return time.monotonic() < self._paused_until

    def blocked(self) -> None:
        with self._lock:
            if self.paused():
                return
            self._paused_until = time.monotonic() + self._pause
            logger.warning('YouTube refused us: no YouTube for %.0f minutes', self._pause / 60)
            self._pause = min(self._pause * 2, self.settings.blocked_pause_max_seconds)

    def transcription_down(self) -> None:
        with self._lock:
            if time.monotonic() >= self._transcription_back_at:
                logger.warning('The transcription is unavailable: no new songs for %.0f s', TRANSCRIPTION_PAUSE_SECONDS)
            self._transcription_back_at = time.monotonic() + TRANSCRIPTION_PAUSE_SECONDS

    def _process(self, task: dict) -> None:
        try:
            result = self.pipeline.run(task)
            if result['status'] != 'retry':
                with self._lock:
                    self._pause = self.settings.blocked_pause_seconds
        except BackendError as error:
            logger.error('Song %s: the backend did not take the result: %s', task['song_id'], error)
        finally:
            with self._lock:
                self._in_flight -= 1

    def run(self) -> None:
        logger.info('Lyrics worker %s: %d songs at a time, %s', self.settings.worker_name,
                    self.settings.songs_in_flight, self.settings.backend_url)
        with ThreadPoolExecutor(self.settings.songs_in_flight, thread_name_prefix='song') as pool:
            while not self.stopping.is_set():
                back_at = max(self._paused_until, self._transcription_back_at)
                if time.monotonic() < back_at:
                    self.stopping.wait(min(30.0, back_at - time.monotonic()))
                    continue
                with self._lock:
                    free = self.settings.songs_in_flight - self._in_flight
                if free <= 0:
                    self.stopping.wait(1.0)
                    continue
                try:
                    tasks = self.backend.claim(free)
                except BackendError as error:
                    logger.error('Claiming failed: %s', error)
                    self.stopping.wait(30.0)
                    continue
                if not tasks:
                    self.stopping.wait(self.settings.idle_seconds)
                    continue
                for task in tasks:
                    with self._lock:
                        self._in_flight += 1
                    pool.submit(self._process, task)
        logger.info('Stopped')


def build(settings: Settings) -> tuple[Backend, Pipeline]:
    names = {job: settings.job_model_name(job) for job in JOBS}
    logger.info('Transcription: %s (OpenRouter); %s: %s', settings.asr_model_name, settings.llm_provider,
                ', '.join(f'{job} {name}' for job, name in names.items()))
    backend = Backend(settings.backend_url, settings.worker_key, settings.worker_name)
    youtube = YouTube(settings.youtube_cookies, settings.youtube_proxy, settings.youtube_pot_provider_url,
                      settings.youtube_pause_seconds)
    models = {name: language_model(settings.llm_provider, name, settings.llm_reasoning) for name in set(names.values())}
    questions = Questions(models[names['tidy']], **{job: models[name] for job, name in names.items()})
    lrclib = Lrclib(settings.lrclib_app_id, settings.lrclib_api_key)
    hymnal = ChurchHub(Path(settings.work_dir) / 'church-hub')
    return backend, Pipeline(settings, backend, youtube, questions, lrclib,
                             Listener(settings.asr_model_name, settings.asr_speed), hymnal)


def check(settings: Settings) -> int:
    """0 when OpenRouter takes the key and YouTube answers this machine, 2 when YouTube refuses it, 1
    on another error."""
    try:
        print(f'OpenRouter: {check_transcription()}')
    except (TranscriptionUnavailable, RuntimeError) as error:
        print(f'OpenRouter does not take the key: {error}', file=sys.stderr)
        return 1
    youtube = YouTube(settings.youtube_cookies, settings.youtube_proxy, settings.youtube_pot_provider_url)
    title, artist = CHECK_SONG
    try:
        candidates = youtube.search(title, artist)
        print(f'Search: {len(candidates)} candidates')
        for candidate in candidates[:3]:
            print(f'  {candidate.video_id} {candidate.describe()}')
        if not candidates:
            return 1
        song = next((c for c in candidates if c.kind == 'music_song'), candidates[0])
        lyrics = youtube.music_lyrics(song.video_id)
        print(f'YouTube Music lyrics: {"timed" if lyrics and lyrics.timed else "plain" if lyrics else "none"}')
        with tempfile.TemporaryDirectory() as folder:
            download = youtube.download(song.video_id, Path(folder), song.cover_url)
            size = download.audio.stat().st_size
            print(f'Download: {download.audio.name}, {size // 1024} KiB, {download.duration_seconds} s, '
                  f'cover {"yes" if download.cover else "no"}, channel {download.channel.get("title")!r}')
        print('YouTube answers this machine.')
        return 0
    except YouTubeBlocked as error:
        print(f'YouTube refuses this machine: {error}', file=sys.stderr)
        return 2
    except Exception as error:  # noqa: BLE001
        print(f'Check failed: {error}', file=sys.stderr)
        return 1


def main() -> None:
    parser = argparse.ArgumentParser(prog='lyrics_worker')
    parser.add_argument('command', nargs='?', default='run', choices=['run', 'check'])
    command = parser.parse_args().command
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s')
    load_env_file()
    if command == 'check':
        sys.exit(check(Settings.from_env(need_backend=False)))
    settings = Settings.from_env()
    backend, pipeline = build(settings)
    runner = Runner(settings, backend, pipeline)
    signal.signal(signal.SIGTERM, lambda *_: runner.stopping.set())
    signal.signal(signal.SIGINT, lambda *_: runner.stopping.set())
    runner.run()
