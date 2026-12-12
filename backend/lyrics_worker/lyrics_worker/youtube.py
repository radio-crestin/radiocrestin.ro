"""YouTube: the candidate uploads of a song, YouTube Music's lyrics of one, and downloading it.

Search goes to YouTube Music (its "songs" and "videos") and to YouTube itself (yt-dlp).

YouTube refuses many downloads from servers ("Sign in to confirm you're not a bot"). Against it:
- yt-dlp solves YouTube's JavaScript challenges with Deno (in the image);
- the bgutil PO Token provider plugin gets the tokens YouTube asks of players, from its server
  (docker-compose's `pot-provider`; YOUTUBE_POT_PROVIDER_URL);
- optionally, a signed-in account's cookies (YOUTUBE_COOKIES, a cookies.txt of a spare account:
  YouTube may ban it) and a proxy (YOUTUBE_PROXY), and a pause between downloads.
When YouTube still refuses, YouTubeBlocked is raised: the song goes back to the queue untouched
and the worker stops using YouTube for a while (main.py). `python -m lyrics_worker check` tries
one search and one download from the machine it runs on.
"""
import re
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import requests

COVER_SIZE = 1200
IMAGE_SUFFIXES = ('.jpg', '.jpeg', '.png', '.webp')
# A song is rarely longer; a longer upload is an album, a concert or a sermon.
MAX_SONG_SECONDS = 15 * 60
# What YouTube says when it refuses us rather than the video.
BLOCKED_SIGNS = ("confirm you're not a bot", 'confirm you’re not a bot', 'sign in to confirm', 'http error 429',
                 'too many requests', 'rate-limited', "content isn't available, try again later",
                 'this content isn’t available, try again later', 'po token')


class YouTubeBlocked(Exception):
    """YouTube refuses this machine, not the song."""


def blocked(error: Exception) -> bool:
    message = str(error).lower()
    return any(sign in message for sign in BLOCKED_SIGNS)


@contextmanager
def refusals_raised():
    """Turns YouTube's refusals into YouTubeBlocked; other errors go through."""
    try:
        yield
    except YouTubeBlocked:
        raise
    except Exception as error:
        if blocked(error):
            raise YouTubeBlocked(str(error)[:500]) from error
        raise


@dataclass(frozen=True)
class Candidate:
    video_id: str
    title: str
    kind: str                    # music_song, music_video or video (the backend's YoutubeKind)
    artists: str = ''
    album: str = ''
    duration_seconds: Optional[float] = None
    channel: str = ''
    views: str = ''
    cover_url: str = ''

    def describe(self) -> str:
        kind = {'music_song': 'YouTube Music song', 'music_video': 'YouTube Music video', 'video': 'YouTube video'}
        parts = [f'[{kind[self.kind]}] {self.title}']
        if self.artists:
            parts.append(f'by {self.artists}')
        if self.album:
            parts.append(f'album {self.album}')
        if self.channel:
            parts.append(f'channel {self.channel}')
        if self.duration_seconds:
            parts.append(f'{int(self.duration_seconds) // 60}:{int(self.duration_seconds) % 60:02d}')
        if self.views:
            parts.append(f'{self.views} views')
        return ' | '.join(parts)


@dataclass
class MusicLyrics:
    lyrics: str
    timed: Optional[list[tuple[float, str]]]   # (seconds, line) when YouTube Music has times
    source: str                                # "Source: LyricFind"


@dataclass
class Download:
    audio: Path
    cover: Optional[Path]
    title: str
    duration_seconds: Optional[float]
    description: str
    album: str
    channel: dict = field(default_factory=dict)  # id, title, handle, url


def _seconds(text: str) -> Optional[float]:
    if not text or not re.fullmatch(r'\d+(:\d{1,2}){1,2}', text):
        return None
    total = 0
    for part in text.split(':'):
        total = total * 60 + int(part)
    return float(total)


def _largest_cover(thumbnails) -> str:
    """YouTube Music's square art at COVER_SIZE (its URLs carry the size: =w60-h60-...). Songs only:
    a music video's search thumbnail is a small frame (400x225), so its download keeps the video's
    best thumbnail (up to 1280x720) instead."""
    if not thumbnails:
        return ''
    url = max(thumbnails, key=lambda t: t.get('width') or 0).get('url', '')
    return re.sub(r'=w\d+-h\d+', f'=w{COVER_SIZE}-h{COVER_SIZE}', url)


class YouTube:
    def __init__(self, cookies: str = '', proxy: str = '', pot_provider_url: str = '', pause_seconds: float = 0.0):
        self.cookies, self.proxy, self.pot_provider_url = cookies, proxy, pot_provider_url
        self.pause_seconds = pause_seconds
        self._local = threading.local()
        self._pause_lock = threading.Lock()
        self._last_download = 0.0

    def _pause(self) -> None:
        """Downloads start at least `pause_seconds` apart: a steady pace looks less like a bot."""
        with self._pause_lock:
            wait = self._last_download + self.pause_seconds - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last_download = time.monotonic()

    def _music(self):
        """A YouTube Music client per thread (its HTTP session is not shared)."""
        if not hasattr(self._local, 'music'):
            from ytmusicapi import YTMusic
            proxies = {'http': self.proxy, 'https': self.proxy} if self.proxy else None
            self._local.music = YTMusic(proxies=proxies)
        return self._local.music

    def _ydl_options(self, **options) -> dict:
        base = {'quiet': True, 'no_warnings': True, 'noprogress': True, 'noplaylist': True,
                'socket_timeout': 30, 'retries': 3}
        if self.cookies:
            base['cookiefile'] = self.cookies
        if self.proxy:
            base['proxy'] = self.proxy
        if self.pot_provider_url:
            base['extractor_args'] = {'youtubepot-bgutilhttp': {'base_url': [self.pot_provider_url]}}
        return {**base, **options}

    def search(self, title: str, artist: str, limit: int = 5) -> list[Candidate]:
        with refusals_raised():
            return self._search(title, artist, limit)

    def _search(self, title: str, artist: str, limit: int) -> list[Candidate]:
        query = f'{artist} {title}'.strip()
        found: dict[str, Candidate] = {}
        for result_filter, kind in (('songs', 'music_song'), ('videos', 'music_video')):
            for item in self._music().search(query, filter=result_filter, limit=limit)[:limit]:
                if not item.get('videoId') or item['videoId'] in found:
                    continue
                found[item['videoId']] = Candidate(
                    video_id=item['videoId'], title=item.get('title') or '', kind=kind,
                    artists=', '.join(a.get('name', '') for a in item.get('artists') or []),
                    album=(item.get('album') or {}).get('name') or '',
                    duration_seconds=item.get('duration_seconds') or _seconds(item.get('duration', '')),
                    views=item.get('views') or '',
                    cover_url=_largest_cover(item.get('thumbnails')) if kind == 'music_song' else '',
                )
        for entry in self._video_search(query, limit):
            if entry.get('id') and entry['id'] not in found:
                found[entry['id']] = Candidate(
                    video_id=entry['id'], title=entry.get('title') or '', kind='video',
                    channel=entry.get('channel') or entry.get('uploader') or '',
                    duration_seconds=entry.get('duration'), views=str(entry.get('view_count') or ''),
                )
        return [c for c in found.values() if not c.duration_seconds or c.duration_seconds <= MAX_SONG_SECONDS]

    def _video_search(self, query: str, limit: int) -> list[dict]:
        from yt_dlp import YoutubeDL
        with YoutubeDL(self._ydl_options(extract_flat='in_playlist', skip_download=True)) as ydl:
            info = ydl.extract_info(f'ytsearch{limit}:{query}', download=False) or {}
        return info.get('entries') or []

    def music_lyrics(self, video_id: str) -> Optional[MusicLyrics]:
        with refusals_raised():
            return self._music_lyrics(video_id)

    def _music_lyrics(self, video_id: str) -> Optional[MusicLyrics]:
        browse_id = self._music().get_watch_playlist(videoId=video_id, limit=1).get('lyrics')
        if not browse_id:
            return None
        found = self._music().get_lyrics(browse_id, timestamps=True)
        if not found or not found.get('lyrics'):
            return None
        if found.get('hasTimestamps'):
            timed = [(line.start_time / 1000, line.text.strip()) for line in found['lyrics']]
            return MusicLyrics('\n'.join(text for _, text in timed).strip(), timed, found.get('source') or '')
        return MusicLyrics(str(found['lyrics']).strip(), None, found.get('source') or '')

    def download(self, video_id: str, folder: Path, cover_url: str = '') -> Download:
        """The upload's best audio stream as it is (no re-encoding), its cover and its details."""
        from yt_dlp import YoutubeDL
        folder.mkdir(parents=True, exist_ok=True)
        options = self._ydl_options(
            format='bestaudio/best',
            outtmpl={'default': str(folder / 'audio.%(ext)s'), 'thumbnail': str(folder / 'cover.%(ext)s')},
            writethumbnail=not cover_url,
        )
        self._pause()
        with refusals_raised(), YoutubeDL(options) as ydl:
            info = ydl.extract_info(f'https://www.youtube.com/watch?v={video_id}', download=True)
        audio = Path(info['requested_downloads'][0]['filepath'])
        cover = self._cover(cover_url, folder)
        return Download(
            audio=audio, cover=cover, title=info.get('title') or '', duration_seconds=info.get('duration'),
            description=info.get('description') or '', album=info.get('album') or '',
            channel={'id': info.get('channel_id') or '', 'title': info.get('channel') or info.get('uploader') or '',
                     'handle': info.get('uploader_id') or '', 'url': info.get('channel_url') or ''},
        )

    @staticmethod
    def _cover(cover_url: str, folder: Path) -> Optional[Path]:
        if cover_url:
            response = requests.get(cover_url, timeout=30)
            if response.ok and response.headers.get('Content-Type', '').startswith('image/'):
                path = folder / 'cover.jpg'
                path.write_bytes(response.content)
                return path
        return next((p for p in sorted(folder.glob('cover.*')) if p.suffix.lower() in IMAGE_SUFFIXES), None)
