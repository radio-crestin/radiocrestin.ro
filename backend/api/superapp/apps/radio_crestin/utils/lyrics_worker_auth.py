"""Whether a request comes from a lyrics worker: X-Lyrics-Worker-Key equal to LYRICS_WORKER_API_KEY."""
import os
import secrets


def is_lyrics_worker(request) -> bool:
    """True only when LYRICS_WORKER_API_KEY is set and the header matches it (constant time)."""
    expected = os.getenv('LYRICS_WORKER_API_KEY', '')
    provided = request.headers.get('X-Lyrics-Worker-Key', '')
    return bool(expected) and secrets.compare_digest(provided.encode(), expected.encode())
