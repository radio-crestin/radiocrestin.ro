"""LRCLIB (lrclib.net): look a recording's lyrics up, and publish the lyrics we transcribed.

Publishing needs a fresh proof of work per request (POST /api/request-challenge, then a nonce
whose SHA-256 with the prefix is at most the target: ~2^24 hashes, ~10 s of one core), as LRCLIB's
own client LRCGET does.
"""
import hashlib
import logging
from typing import Optional

import requests

logger = logging.getLogger(__name__)

API = 'https://lrclib.net'
TIMEOUT = 20
USER_AGENT = 'RadioCrestin (https://www.radiocrestin.ro)'


class Lrclib:
    def __init__(self, app_id: str = '', api_key: str = '', session: Optional[requests.Session] = None):
        self.session = session or requests.Session()
        self.session.headers['User-Agent'] = USER_AGENT
        if app_id:
            self.session.headers['Lrclib-App-Id'] = app_id
        if api_key:
            self.session.headers['Lrclib-Api-Key'] = api_key

    def get(self, title: str, artist: str, duration: Optional[float] = None) -> Optional[dict]:
        """LRCLIB's record of the song (with this duration, ±2 s, when given), None without one. It looks songs
        up by title and artist: without both it answers 400, so it is not asked."""
        if not title.strip() or not artist.strip():
            return None
        params = {'track_name': title, 'artist_name': artist}
        if duration:
            params['duration'] = round(duration)
        response = self.session.get(f'{API}/api/get', params=params, timeout=TIMEOUT)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()

    def publish(self, title: str, artist: str, album: str, duration: float, lyrics: str, synced: str) -> bool:
        challenge = self.session.post(f'{API}/api/request-challenge', timeout=TIMEOUT)
        challenge.raise_for_status()
        prefix, target = challenge.json()['prefix'], challenge.json()['target']
        token = f'{prefix}:{solve(prefix, target)}'
        response = self.session.post(f'{API}/api/publish', headers={'X-Publish-Token': token}, timeout=TIMEOUT, json={
            'trackName': title, 'artistName': artist, 'albumName': album, 'duration': round(duration),
            'plainLyrics': lyrics, 'syncedLyrics': synced,
        })
        if response.status_code != 201:
            logger.warning('LRCLIB refused %r by %r: %s %s', title, artist, response.status_code, response.text[:200])
            return False
        return True


def solve(prefix: str, target_hex: str) -> str:
    """The nonce whose SHA-256 of prefix + nonce is at most the target."""
    target = bytes.fromhex(target_hex)
    base = hashlib.sha256(prefix.encode())
    nonce = 0
    while True:
        attempt = base.copy()
        attempt.update(str(nonce).encode())
        if attempt.digest() <= target:
            return str(nonce)
        nonce += 1


def plain_from_synced(synced: str) -> str:
    from .text import TIME_TAG
    return '\n'.join(TIME_TAG.sub('', line).strip() for line in (synced or '').splitlines()).strip()
