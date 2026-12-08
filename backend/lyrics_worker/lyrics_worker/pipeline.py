"""One song, from the station's metadata to the result the backend stores.

1. Find the recording: YouTube Music and YouTube candidates; the small model picks the one that is
   the song (or says the metadata is not a song). A song sent back to be transcribed again reuses
   its stored recording.
2. Download its audio, cover and details (channel, description).
3. Gather lyrics, free sources first: YouTube Music's and LRCLIB's. The video description's (a
   question to the small model) only when neither has lyrics, or, after listening, when neither has
   the words sung.
4. Listen: the vocals are separated and transcribed. A source whose words are not what is sung
   has a problem; when none is right (or an editor asked), the transcript, tidied by the small
   model, becomes our lyrics. The backend shows ours, then YouTube's, then LRCLIB's.
5. Time the version the apps show (SHOWN_ORDER: the first that matches) on the recording: YouTube
   Music's times when it has them (same recording), else forced alignment of the lines in the order
   they are sung; the next one only if that fails. Measured on 51 songs, a found version's words are
   the people's (ours differ from YouTube Music's by a median 25% of words), so ours stay the last resort.
6. Fingerprint the recording (the stations' audio is matched against it), store the files, and
   publish our lyrics to LRCLIB when it had none that match.

Each stage takes a semaphore of its own (config.py: SEARCH_CONCURRENCY, DOWNLOAD_CONCURRENCY,
LLM_CONCURRENCY, GPU_JOBS, CPU_JOBS), so songs overlap: one downloads while another is transcribed.
"""
import logging
import shutil
import threading
import time
import traceback
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from . import text, word_timing
from .backend import redacted
from .config import LANGUAGE_NAMES, Settings
from .llm import NOT_A_SONG_CONFIDENCE
from .lrclib import plain_from_synced
from .models import ModelsUnavailable
from .youtube import YouTubeBlocked

logger = logging.getLogger(__name__)

# YouTube descriptions shorter than this hold no lyrics.
MIN_DESCRIPTION_CHARS = 150
# A pause between lines this long is shown as an empty line.
PAUSE_SECONDS = 3.0
# The order the backend shows a song's versions in (services/song_lyrics_versions.py PRIORITY).
SHOWN_ORDER = ('ai', 'youtube', 'lrclib')


@dataclass
class Version:
    source: str
    lyrics: str
    timed: Optional[list[tuple[float, str]]] = None
    synced_lyrics: str = ''
    synced_to_recording: bool = False
    matches_audio: Optional[bool] = None
    audio_similarity: Optional[float] = None
    external_id: str = ''

    def body(self, language: str) -> dict:
        return {'source': self.source, 'lyrics': self.lyrics, 'synced_lyrics': self.synced_lyrics,
                'synced_to_recording': self.synced_to_recording, 'matches_audio': self.matches_audio,
                'audio_similarity': self.audio_similarity, 'language': language, 'external_id': self.external_id}


@dataclass
class Recording:
    video_id: str
    audio: Path
    duration_seconds: Optional[float]
    description: str = ''
    album: str = ''
    cover: Optional[Path] = None
    stored: bool = False        # already in our bucket (a song transcribed again)


class Pipeline:
    def __init__(self, settings: Settings, backend, youtube, questions, lrclib, models):
        """`models`: vocals(path, folder), transcribe(wav, context, language), align(lines, wav, language),
        fingerprint(path) - models.RemoteModels, or fakes in tests."""
        self.settings, self.backend, self.youtube, self.questions = settings, backend, youtube, questions
        self.lrclib, self.models = lrclib, models
        self._stages = {name: threading.BoundedSemaphore(size) for name, size in (
            ('search', settings.search_concurrency), ('download', settings.download_concurrency),
            ('llm', settings.llm_concurrency), ('gpu', settings.gpu_jobs), ('cpu', settings.cpu_jobs))}
        # Called when YouTube refuses us or a model server does not answer, and asked before each
        # song whether the worker is paused for YouTube (main.py).
        self.on_blocked = lambda: None
        self.on_models_down = lambda: None
        self.paused = lambda: False

    @contextmanager
    def _stage(self, name: str, timings: dict):
        with self._stages[name]:
            started = time.monotonic()
            try:
                yield
            finally:
                timings[name] = timings.get(name, 0.0) + time.monotonic() - started

    def run(self, task: dict) -> dict:
        """Processes the song and sends its result; returns the result."""
        folder = Path(self.settings.work_dir) / f'song-{task["song_id"]}'
        folder.mkdir(parents=True, exist_ok=True)
        timings: dict[str, float] = {}
        try:
            if self.paused():
                raise YouTubeBlocked('paused after an earlier refusal')
            result = self.process(task, folder, timings)
        except YouTubeBlocked as error:
            # Not the song's fault: back to the queue without using one of its attempts.
            result = {'status': 'retry', 'error': redacted(f'YouTube refused us: {error}')[:4000]}
            self.on_blocked()
        except ModelsUnavailable as error:
            result = {'status': 'retry', 'error': redacted(f'A model server did not answer: {error}')[:4000]}
            self.on_models_down()
        except Exception as error:  # noqa: BLE001 - every failure is reported, the backend retries
            details = redacted(f'{error}\n{traceback.format_exc(limit=5)}')
            logger.error('Song %s failed: %s', task['song_id'], details)
            result = {'status': 'failed', 'error': details[:4000]}
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        self.backend.result(task['song_id'], result)
        logger.info('Song %s %r by %r: %s, %s', task['song_id'], task['title'], task['artist'], result['status'],
                    ', '.join(f'{name} {seconds:.1f}s' for name, seconds in timings.items()))
        return result

    def process(self, task: dict, folder: Path, timings: dict) -> dict:
        title, artist = task['title'], task['artist']
        result: dict = {'status': 'done', 'lyrics': []}
        recording = self._stored_recording(task, folder, timings)
        if recording is None:
            found = self._find(title, artist, timings)
            if isinstance(found, dict):
                return {**found, 'lyrics': self._lrclib_only(title, artist, timings)}
            candidate, verdict = found
            with self._stage('download', timings):
                download = self.youtube.download(candidate.video_id, folder, candidate.cover_url)
            recording = Recording(candidate.video_id, download.audio, download.duration_seconds or
                                  candidate.duration_seconds, download.description, download.album, download.cover)
            result['youtube'] = {
                'video_id': candidate.video_id, 'kind': candidate.kind, 'title': download.title or candidate.title,
                'duration_seconds': recording.duration_seconds, 'confidence': verdict.confidence,
                'reason': verdict.reason, 'channel': {**download.channel, 'thumbnail_url': ''},
            }

        versions = self._gathered(task, recording, timings)
        context = f'{title} - {artist}'
        # The language the lyrics we found are in, else the first we write lyrics in.
        spoken = text.language_of('\n'.join(v.lyrics for v in versions)) or self.settings.languages[0]
        with self._stage('gpu', timings):
            # Timed by heard words, nothing is aligned on the vocals: no separation.
            separate = self.settings.separate_vocals and self.settings.timing == 'align'
            wav = self.models.vocals(recording.audio, folder) if separate else recording.audio
            # A transcription API hears the whole mix better than the separated vocals (models.OpenRouterSpeech).
            heard = recording.audio if getattr(self.models, 'hears_the_mix', False) else wav
            transcript = self.models.transcribe(heard, context, spoken)
        sung = transcript.text if text.heard_singing(transcript.text, context) else ''
        language = spoken if spoken in self.settings.languages else ''
        self._check(versions, sung)
        if sung and versions and all(v.source == 'lrclib' and not v.matches_audio for v in versions):
            # LRCLIB had lyrics, but not the ones sung: the description may (one question).
            if described := self._described(task, recording, timings):
                self._check([described], sung)
                versions.insert(0, described)
        # Ours only where every source is missing or clearly not the song (or an editor asked).
        if sung and language and (task['reprocess'] or all(v.matches_audio is False for v in versions)):
            with self._stage('llm', timings):
                ours = self.questions.tidy_transcript(title, artist, sung, LANGUAGE_NAMES[language])
            if ours:
                versions.append(Version('ai', text.plain(text.sung_lines(ours)), matches_audio=True,
                                        audio_similarity=text.similarity(ours, sung)))
        if language:
            for version in sorted((v for v in versions if v.matches_audio), key=lambda v: SHOWN_ORDER.index(v.source)):
                self._time(version, title, artist, sung, wav, language, timings, transcript.words)
                if version.synced_to_recording:
                    break

        with self._stage('cpu', timings):
            result['fingerprint'] = self.models.fingerprint(recording.audio)
        if not recording.stored:
            result['audio'] = self.backend.upload(task['song_id'], 'audio', recording.video_id, recording.audio)
            if recording.cover:
                result['cover'] = self.backend.upload(task['song_id'], 'cover', recording.video_id, recording.cover)
        result['lrclib_published'] = self._publish(task, recording, versions, timings)
        result['lyrics'] = [version.body(spoken) for version in versions]
        return result

    def _stored_recording(self, task: dict, folder: Path, timings: dict) -> Optional[Recording]:
        """A song sent back to be transcribed again keeps the recording we stored."""
        if not (task.get('reprocess') and task.get('audio_url') and task.get('youtube_video_id')):
            return None
        with self._stage('download', timings):
            audio = self.backend.download(task['audio_url'], folder / 'audio.stored')
        return Recording(task['youtube_video_id'], audio, task.get('duration_seconds'), stored=True)

    def _find(self, title: str, artist: str, timings: dict):
        """(candidate, verdict), or the result to send when there is no recording to process."""
        with self._stage('search', timings):
            candidates = self.youtube.search(title, artist)
        if not candidates:
            return {'status': 'no_match', 'error': 'Nothing on YouTube'}
        with self._stage('llm', timings):
            verdict = self.questions.choose_video(title, artist, candidates)
        if not verdict.is_song and verdict.confidence >= NOT_A_SONG_CONFIDENCE:
            return {'status': 'not_a_song', 'error': verdict.reason}
        if verdict.choice is None or verdict.confidence < self.settings.min_match_confidence:
            return {'status': 'no_match', 'error': f'No upload matched ({verdict.confidence:.2f}): {verdict.reason}'}
        candidate = candidates[verdict.choice]
        if not text.names_song(title, artist, candidate.title, f'{candidate.artists} {candidate.channel}'):
            return {'status': 'no_match', 'error': f'The model chose an upload that does not name the song: '
                                                  f'{candidate.title}'[:1000]}
        return candidate, verdict

    def _lrclib_only(self, title: str, artist: str, timings: dict) -> list[dict]:
        with self._stage('search', timings):
            record = self.lrclib.get(title, artist)
        version = self._lrclib_version(record)
        return [version.body('')] if version else []

    @staticmethod
    def _lrclib_version(record: Optional[dict]) -> Optional[Version]:
        if not record or record.get('instrumental'):
            return None
        synced = (record.get('syncedLyrics') or '').strip()
        lyrics = (record.get('plainLyrics') or '').strip() or plain_from_synced(synced)
        if not lyrics:
            return None
        return Version('lrclib', lyrics, synced_lyrics=synced, external_id=str(record.get('id') or ''))

    def _gathered(self, task: dict, recording: Recording, timings: dict) -> list[Version]:
        """The free sources' lyrics of the recording (YouTube Music's, LRCLIB's); the description's
        when neither has any."""
        versions = []
        with self._stage('search', timings):
            music = self._quietly(self.youtube.music_lyrics, recording.video_id)
        if music:
            versions.append(Version('youtube', music.lyrics, timed=music.timed, external_id=recording.video_id))
        with self._stage('search', timings):
            record = self._quietly(self.lrclib.get, task['title'], task['artist'], recording.duration_seconds)
        if lrclib := self._lrclib_version(record):
            versions.append(lrclib)
        if not versions and (described := self._described(task, recording, timings)):
            versions.append(described)
        return versions

    def _described(self, task: dict, recording: Recording, timings: dict) -> Optional[Version]:
        """The lyrics the video's description holds, copied out by the small model."""
        if len(recording.description) < MIN_DESCRIPTION_CHARS:
            return None
        with self._stage('llm', timings):
            described = self._quietly(self.questions.lyrics_from_description,
                                      task['title'], task['artist'], recording.description)
        return Version('youtube', described, external_id=recording.video_id) if described else None

    @staticmethod
    def _quietly(call, *args):
        """A lookup that may fail without failing the song (but YouTube refusing us stops it)."""
        try:
            return call(*args)
        except YouTubeBlocked:
            raise
        except Exception as error:  # noqa: BLE001
            logger.warning('%s failed: %s', getattr(call, '__name__', call), error)
            return None

    def _check(self, versions: list[Version], sung: str) -> None:
        """Whether each version's words are what is sung: yes, no, or unknown (None) when the
        transcript cannot tell, or there is none."""
        if not sung:
            return
        for version in versions:
            version.audio_similarity = text.similarity(version.lyrics, sung)
            if version.audio_similarity >= self.settings.lyrics_match_threshold:
                version.matches_audio = True
            elif version.audio_similarity < self.settings.lyrics_mismatch_threshold:
                version.matches_audio = False

    def _time(self, version: Version, title: str, artist: str, sung: str, wav: Path, language: str,
              timings: dict, words: tuple = ()) -> None:
        """Synced lyrics on the recording: YouTube Music's own times, else lines aligned on it (TIMING=align)
        or placed by the words heard (TIMING=words)."""
        if version.timed:
            version.synced_lyrics, version.synced_to_recording = text.lrc(version.timed), True
            return
        lines = text.sung_lines(version.lyrics)
        if version.source != 'ai':
            with self._stage('llm', timings):
                arranged = self._quietly(self.questions.arrange_as_sung, title, artist, version.lyrics, sung)
            if arranged:
                lines = text.sung_lines(arranged)
        sung_lines = [line for line in lines if line]
        if self.settings.timing == 'words':
            alignment = word_timing.aligned(sung_lines, words)
        else:
            with self._stage('gpu', timings):
                alignment = self.models.align(sung_lines, wav, language)
            if alignment is not None and alignment.score < self.settings.min_alignment_score:
                alignment = None
        if alignment is None:
            return
        timed: list[tuple[float, str]] = []
        for index, line in enumerate(alignment.lines):
            if index and line.start - alignment.lines[index - 1].end >= PAUSE_SECONDS:
                timed.append((alignment.lines[index - 1].end, ''))
            timed.append((line.start, line.text))
        version.synced_lyrics, version.synced_to_recording = text.lrc(timed), True

    def _publish(self, task: dict, recording: Recording, versions: list[Version], timings: dict) -> bool:
        """Our lyrics go to LRCLIB when it had none that match the recording."""
        ours = next((v for v in versions if v.source == 'ai' and v.synced_to_recording), None)
        theirs = next((v for v in versions if v.source == 'lrclib'), None)
        if (not self.settings.lrclib_publish or ours is None or not recording.duration_seconds
                or (theirs is not None and theirs.matches_audio is not False)):
            return False
        with self._stage('cpu', timings):
            return bool(self._quietly(self.lrclib.publish, task['title'], task['artist'], recording.album,
                                      recording.duration_seconds, ours.lyrics, ours.synced_lyrics))
