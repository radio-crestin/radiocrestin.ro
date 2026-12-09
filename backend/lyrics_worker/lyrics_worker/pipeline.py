"""One song, from the station's metadata to the result the backend stores.

1. Find the recording: YouTube Music and YouTube candidates; the small model picks the one that is
   the song (or says the metadata is not a song). An upload another song already has makes this song
   a duplicate of it: the backend merges the two, and nothing is downloaded or transcribed. A song
   sent back to be transcribed again reuses its stored recording.
2. Download its audio, cover and details (channel, description).
3. Gather lyrics, free sources first: YouTube Music's and LRCLIB's. The video description's (a
   question to the small model) only when neither has lyrics, or, after listening, when neither has
   the words sung.
4. Listen: the whole mix is transcribed, each word with its time (listener.py: OpenRouter, no GPU). The
   words sung find the song in church-hub's library of Resurse Creștine's songs (church_hub.py): its verses,
   people-written, are shown first, timed by the words heard, and its page is linked from the song as their
   source (they are never sent to LRCLIB). A source whose words are not what is sung has a problem; when none
   is right (or an editor asked) and Resurse Creștine has not the song, the transcript, tidied by the small
   model, becomes our lyrics. The backend shows Resurse Creștine's, then ours, YouTube's, LRCLIB's.
5. Time the version the apps show (SHOWN_ORDER: the first that matches) on the recording, and name its
   parts (verse, chorus, bridge...: one small question, by line number). YouTube
   Music's times when it has them (same recording), else the lines placed by the words heard
   (word_timing.py); the next one only if that fails. Found lyrics are the people's (ours differ from
   YouTube Music's by a median 14% of words), so ours stay the last resort.
6. Describe the song (song_details.py): the small model hears 20 s of it and reads all of the above;
   its kind, language, genres, moods, themes, the backend's categories that fit, and its real title.
7. Fingerprint the recording (the stations' audio is matched against it), store the files, and
   publish our lyrics to LRCLIB when it had none that match (LRCLIB_PUBLISH=0 turns it off).

Each stage takes a semaphore of its own (config.py: SEARCH_CONCURRENCY, DOWNLOAD_CONCURRENCY,
LLM_CONCURRENCY, TRANSCRIPTION_CONCURRENCY, CPU_JOBS), so songs overlap: one downloads while another is
transcribed.
"""
import logging
import shutil
import threading
import time
import traceback
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from . import audio, song_details, text, word_timing
from .backend import redacted
from .config import LANGUAGE_NAMES, Settings
from .llm import NOT_A_SONG_CONFIDENCE
from .lrclib import plain_from_synced
from .listener import Transcript, TranscriptionUnavailable
from .youtube import YouTubeBlocked

logger = logging.getLogger(__name__)

# YouTube descriptions shorter than this hold no lyrics.
MIN_DESCRIPTION_CHARS = 150
# A pause between lines this long is shown as an empty line.
PAUSE_SECONDS = 3.0
# The order the backend shows a song's versions in (services/song_lyrics_versions.py PRIORITY).
SHOWN_ORDER = ('resurse_crestine', 'ai', 'youtube', 'lrclib')
# Fewer lines than this have no parts worth naming.
MIN_SECTION_LINES = 4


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
    sections: list = field(default_factory=list)    # [{kind, first, last}]: the parts of the lines the apps show
    # Each timed line's words with the time each was heard, [word, start, end] (word_timing.Alignment.words).
    word_times: list = field(default_factory=list)

    def body(self, language: str) -> dict:
        return {'source': self.source, 'lyrics': text.house_spelling(self.lyrics),
                'synced_lyrics': text.house_spelling(self.synced_lyrics),
                'synced_to_recording': self.synced_to_recording, 'matches_audio': self.matches_audio,
                'audio_similarity': self.audio_similarity, 'language': language, 'external_id': self.external_id,
                'sections': self.sections,
                'word_times': [[[text.house_spelling(word), start, end] for word, start, end in line]
                               for line in self.word_times]}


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
    def __init__(self, settings: Settings, backend, youtube, questions, lrclib, listener, hymnal=None):
        """`listener`: transcribe(audio, language), fingerprint(path) - listener.Listener, or a fake in tests;
        `hymnal`: find(sung, threshold), church-hub's library (church_hub.ChurchHub), or None."""
        self.settings, self.backend, self.youtube, self.questions = settings, backend, youtube, questions
        self.lrclib, self.listener, self.hymnal = lrclib, listener, hymnal
        self._stages = {name: threading.BoundedSemaphore(size) for name, size in (
            ('search', settings.search_concurrency), ('download', settings.download_concurrency),
            ('llm', settings.llm_concurrency), ('transcription', settings.transcription_concurrency),
            ('cpu', settings.cpu_jobs))}
        # Called when YouTube refuses us or the transcription is unavailable, and asked before each
        # song whether the worker is paused for YouTube (main.py).
        self.on_blocked = lambda: None
        self.on_transcription_down = lambda: None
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
        except TranscriptionUnavailable as error:
            result = {'status': 'retry', 'error': redacted(f'The transcription was unavailable: {error}')[:4000]}
            self.on_transcription_down()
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
            youtube = {'video_id': candidate.video_id, 'kind': candidate.kind, 'title': candidate.title,
                       'confidence': verdict.confidence, 'reason': verdict.reason}
            if other := self.backend.recorded(task['song_id'], candidate.video_id):
                return {'status': 'duplicate', 'duplicate_of': other, 'youtube': youtube, 'lyrics': []}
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
        transcript = self._kept_transcript(task, recording, spoken)
        if transcript is None:
            with self._stage('transcription', timings):
                transcript = self.listener.transcribe(recording.audio, spoken)
        transcript = Transcript(text.house_spelling(transcript.text), transcript.language,
                                tuple((start, end, text.house_spelling(word)) for start, end, word in transcript.words))
        result['transcript'] = {'video_id': recording.video_id, 'model': self._hearing_model(),
                                'language': transcript.language, 'text': transcript.text,
                                'words': [[round(start, 2), round(end, 2), word] for start, end, word in transcript.words]}
        sung = transcript.text if text.heard_singing(transcript.text, context) else ''
        language = spoken if spoken in self.settings.languages else ''
        if sung and (hymnal := self._hymnal(sung, timings)):
            # Resurse Creștine's verses, people-written and found by the words sung: shown first, timed by MAI.
            result['resurse_crestine'] = {'number': hymnal.number, 'url': hymnal.url}
            versions.append(Version('resurse_crestine', hymnal.lyrics, external_id=hymnal.number))
        self._check(versions, sung)
        hymnal_sung = any(v.source == 'resurse_crestine' and v.matches_audio for v in versions)
        if sung and versions and all(v.source == 'lrclib' and not v.matches_audio for v in versions):
            # LRCLIB had lyrics, but not the ones sung: the description may (one question).
            if described := self._described(task, recording, timings):
                self._check([described], sung)
                versions.insert(0, described)
        # Ours only where every source is missing or clearly not the song (or an editor asked), and never
        # over Resurse Creștine's verses of what is sung.
        if sung and language and not hymnal_sung and (task['reprocess']
                                                     or all(v.matches_audio is False for v in versions)):
            with self._stage('llm', timings):
                ours = self.questions.tidy_transcript(title, artist, sung, LANGUAGE_NAMES[language])
            if ours:
                versions.append(Version('ai', text.plain(text.sung_lines(ours)), matches_audio=True,
                                        audio_similarity=text.similarity(ours, sung)))
        if language:
            for version in sorted((v for v in versions if v.matches_audio), key=lambda v: SHOWN_ORDER.index(v.source)):
                self._time(version, title, artist, sung, transcript.words, timings)
                if version.synced_to_recording:
                    break

        if not task.get('editors_lyrics') and (shown := self._shown(versions)):
            shown.sections = self._sections(shown, title, artist, timings)
        if details := self._details(task, recording, result.get('youtube') or {}, versions, sung, timings):
            result['details'] = details
        with self._stage('cpu', timings):
            result['fingerprint'] = self.listener.fingerprint(recording.audio)
        if not recording.stored:
            result['audio'] = self.backend.upload(task['song_id'], 'audio', recording.video_id, recording.audio)
            if recording.cover:
                result['cover'] = self.backend.upload(task['song_id'], 'cover', recording.video_id, recording.cover)
        result['lrclib_published'] = self._publish(task, recording, versions, timings)
        result['lyrics'] = [version.body(spoken) for version in versions]
        return result

    def _details(self, task: dict, recording: Recording, youtube: dict, versions: list[Version], sung: str,
                 timings: dict) -> Optional[dict]:
        """What the song is like, from the small model; None when it does not answer (the song goes on)."""
        shown = next((v for source in SHOWN_ORDER for v in versions if v.source == source and v.matches_audio), None)
        lyrics = shown.lyrics if shown else (versions[0].lyrics if versions else sung)
        upload = {'title': youtube.get('title', ''), 'channel': (youtube.get('channel') or {}).get('title', ''),
                  'album': recording.album, 'duration_seconds': recording.duration_seconds,
                  'description': recording.description}
        with self._stage('cpu', timings):
            clip = self._quietly(audio.clip_mp3, recording.audio, song_details.clip_start(recording.duration_seconds),
                                 song_details.CLIP_SECONDS)
        with self._stage('llm', timings):
            return self._quietly(self.questions.describe, task['title'], task['artist'], upload, lyrics,
                                 task.get('categories') or [], clip or None)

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
            record = self._quietly(self.lrclib.get, title, artist)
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

    def _hearing_model(self) -> str:
        return str(getattr(self.listener, 'model', ''))

    def _kept_transcript(self, task: dict, recording: Recording, language: str) -> Optional[Transcript]:
        """The transcript the backend kept of this very upload, by the same model in the same language: hearing
        it again would cost the same and change nothing."""
        kept = task.get('transcript') or {}
        if (kept.get('video_id') != recording.video_id or kept.get('model') != self._hearing_model()
                or kept.get('language') != language or not kept.get('text')):
            return None
        words = tuple((float(start), float(end), str(word)) for start, end, word in kept.get('words') or [])
        return Transcript(str(kept['text']), language, words)

    @staticmethod
    def _shown(versions: list[Version]) -> Optional[Version]:
        """The version the backend will show (services/song_lyrics_versions.py `best`)."""
        return next((v for source in SHOWN_ORDER for v in versions
                     if v.source == source and v.matches_audio is not False and v.lyrics.strip()), None)

    def _sections(self, version: Version, title: str, artist: str, timings: dict) -> list[dict]:
        """The parts (verse, chorus, bridge...) of the lines the apps show: the timed ones when there are."""
        lines = text.lrc_lines(version.synced_lyrics) if version.synced_lyrics else \
            [line for line in text.sung_lines(version.lyrics) if line]
        if len(lines) < MIN_SECTION_LINES:
            return []
        with self._stage('llm', timings):
            return self._quietly(self.questions.label_sections, title, artist, lines) or []

    def _hymnal(self, sung: str, timings: dict):
        """The song in church-hub's library of Resurse Creștine's songs whose verses are what is sung
        (church_hub.HymnalSong), or None."""
        if self.hymnal is None:
            return None
        with self._stage('cpu', timings):
            return self._quietly(self.hymnal.find, sung, self.settings.lyrics_match_threshold)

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

    def _time(self, version: Version, title: str, artist: str, sung: str, words: tuple, timings: dict) -> None:
        """Synced lyrics on the recording: YouTube Music's own times, else the lines placed by the words
        heard (word_timing.py)."""
        if version.timed:
            version.synced_lyrics, version.synced_to_recording = text.lrc(version.timed), True
            # YouTube Music times its lines; each word's time is still the one heard.
            if alignment := word_timing.aligned([line for _, line in version.timed if line], words):
                version.word_times = alignment.words
            return
        lines = text.sung_lines(version.lyrics)
        if version.source != 'ai':
            with self._stage('llm', timings):
                arranged = self._quietly(self.questions.arrange_as_sung, title, artist, version.lyrics, sung)
            if arranged:
                lines = text.sung_lines(arranged)
        alignment = word_timing.aligned([line for line in lines if line], words)
        if alignment is None:
            return
        timed: list[tuple[float, str]] = []
        for index, line in enumerate(alignment.lines):
            if index and line.start - alignment.lines[index - 1].end >= PAUSE_SECONDS:
                timed.append((alignment.lines[index - 1].end, ''))
            timed.append((line.start, line.text))
        version.synced_lyrics, version.synced_to_recording = text.lrc(timed), True
        version.word_times = alignment.words

    def _publish(self, task: dict, recording: Recording, versions: list[Version], timings: dict) -> bool:
        """Our lyrics go to LRCLIB when it had none that match the recording."""
        ours = next((v for v in versions if v.source == 'ai' and v.synced_to_recording), None)
        theirs = next((v for v in versions if v.source == 'lrclib'), None)
        if (not self.settings.lrclib_publish or ours is None or not recording.duration_seconds
                or (theirs is not None and theirs.matches_audio is not False)):
            return False
        with self._stage('cpu', timings):
            return bool(self._quietly(self.lrclib.publish, task['title'], task['artist'], recording.album,
                                      recording.duration_seconds, text.house_spelling(ours.lyrics),
                                      text.house_spelling(ours.synced_lyrics)))
