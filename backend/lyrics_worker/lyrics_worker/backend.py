"""The backend's lyrics worker API (backend/api/.../views/lyrics_worker_api.py)."""
import logging
import time
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

TIMEOUT = (10, 120)
ATTEMPTS = 3


class BackendError(Exception):
    pass


class Backend:
    def __init__(self, base_url: str, key: str, worker: str, session: requests.Session | None = None):
        self.base_url = base_url.rstrip('/')
        self.worker = worker
        self.session = session or requests.Session()
        self.session.headers.update({'X-Lyrics-Worker-Key': key, 'User-Agent': 'RadioCrestin-LyricsWorker'})

    def _request(self, method: str, url: str, **kwargs) -> requests.Response:
        for attempt in range(1, ATTEMPTS + 1):
            try:
                response = self.session.request(method, url, timeout=TIMEOUT, **kwargs)
            except requests.RequestException as error:
                if attempt == ATTEMPTS:
                    raise BackendError(f'{method} {url}: {error}') from error
                time.sleep(2 ** attempt)
                continue
            if response.status_code >= 500 and attempt < ATTEMPTS:
                time.sleep(2 ** attempt)
                continue
            return response
        raise AssertionError('unreachable')

    def _post(self, path: str, body: dict) -> dict:
        response = self._request('POST', f'{self.base_url}{path}', json={'worker': self.worker, **body})
        if response.status_code >= 400:
            raise BackendError(f'POST {path}: {response.status_code} {response.text[:300]}')
        return response.json()

    def claim(self, limit: int) -> list[dict]:
        return self._post('/api/v1/lyrics-worker/claim/', {'limit': limit})['songs']

    def upload(self, song_id: int, kind: str, video_id: str, path: Path) -> str:
        """Stores a file of the song where the backend says; returns its name for the result."""
        target = self._post(f'/api/v1/lyrics-worker/songs/{song_id}/upload/', {
            'kind': kind, 'video_id': video_id, 'extension': path.suffix.lstrip('.')})
        with open(path, 'rb') as data:
            # A presigned URL carries its own permission: no backend key goes to the bucket.
            response = requests.request(target['method'], target['url'], data=data,
                                        headers=target.get('headers') or {}, timeout=TIMEOUT)
        if response.status_code >= 400:
            raise BackendError(f'upload of {path.name}: {response.status_code} {response.text[:300]}')
        return target['name']

    def download(self, url: str, path: Path) -> Path:
        with requests.get(url, stream=True, timeout=TIMEOUT) as response:
            response.raise_for_status()
            with open(path, 'wb') as out:
                for chunk in response.iter_content(1 << 20):
                    out.write(chunk)
        return path

    def result(self, song_id: int, body: dict) -> dict:
        return self._post(f'/api/v1/lyrics-worker/songs/{song_id}/result/', body)
