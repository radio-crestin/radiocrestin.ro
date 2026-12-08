"""OpenRouter's API (OPENROUTER_API_KEY): transcription with word times (ASR_MODEL) and the small model's
questions (LLM_PROVIDER=openrouter, LLM_MODEL)."""
import os
import time

import requests

URL = 'https://openrouter.ai/api/v1'
# Requests, the first included; 1, 2, 4 s between them.
ATTEMPTS = 4
# Out of credits (402), rate limited (429), the provider down (5xx): it passes, so the song waits.
UNAVAILABLE = frozenset({402, 408, 429, 500, 502, 503, 504})


class Unavailable(Exception):
    pass


def post(path: str, body: dict, timeout: float) -> dict:
    """The JSON answer to a POST; Unavailable when OpenRouter keeps refusing for a while, RuntimeError
    for a request it rejects."""
    return _request('post', path, timeout, body)


def get(path: str, timeout: float) -> dict:
    return _request('get', path, timeout)


def _request(method: str, path: str, timeout: float, body: dict = None) -> dict:
    response = None
    for attempt in range(ATTEMPTS):
        if attempt:
            time.sleep(2 ** (attempt - 1))
        try:
            response = getattr(requests, method)(f'{URL}{path}', timeout=timeout,
                                                 headers={'Authorization': f"Bearer {os.environ['OPENROUTER_API_KEY']}"},
                                                 **({'json': body} if body is not None else {}))
        except (requests.ConnectionError, requests.Timeout) as error:
            response, failure = None, f'{URL}{path}: {type(error).__name__}'
            continue
        if response.status_code not in UNAVAILABLE:
            break
        failure = f'{URL}{path}: HTTP {response.status_code}: {response.text[:300]}'
    if response is None or response.status_code in UNAVAILABLE:
        raise Unavailable(failure)
    if not response.ok:
        raise RuntimeError(f'{URL}{path}: HTTP {response.status_code}: {response.text[:500]}')
    return response.json()
