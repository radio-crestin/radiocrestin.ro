"""OpenRouter's API (OPENROUTER_API_KEY): the small model's questions (LLM_PROVIDER=openrouter) and
transcription (ASR_PROVIDER=openrouter), with the models named by LLM_MODEL and ASR_MODEL."""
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
    response = None
    for attempt in range(ATTEMPTS):
        if attempt:
            time.sleep(2 ** (attempt - 1))
        try:
            response = requests.post(f'{URL}{path}', json=body, timeout=timeout,
                                     headers={'Authorization': f"Bearer {os.environ['OPENROUTER_API_KEY']}"})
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
