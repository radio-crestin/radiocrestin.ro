"""OpenRouter: the small model's questions and transcription, as sent and as read back."""
import base64
import json
from types import SimpleNamespace

import pytest

from lyrics_worker import audio, openrouter
from lyrics_worker.llm import CHOOSE_SCHEMA, LanguageModelError, OpenRouterModel
from lyrics_worker.listener import Listener, TranscriptionUnavailable, check


@pytest.fixture
def api(monkeypatch):
    """requests.post as OpenRouter: answers in turn from `answers`, keeps each request."""
    calls, answers = [], []

    def post(url, json=None, timeout=None, headers=None):
        calls.append({'url': url, 'body': json, 'headers': headers})
        status, body = answers.pop(0)
        return SimpleNamespace(status_code=status, ok=status < 400, text=str(body), json=lambda: body)

    monkeypatch.setenv('OPENROUTER_API_KEY', 'or-key')
    monkeypatch.setattr(openrouter.requests, 'post', post)
    monkeypatch.setattr(openrouter.requests, 'get', post)
    monkeypatch.setattr(openrouter.time, 'sleep', lambda seconds: None)
    return SimpleNamespace(calls=calls, answers=answers)


def chat_answer(content, finish_reason='stop'):
    return {'choices': [{'message': {'content': content}, 'finish_reason': finish_reason}]}


def test_a_question_is_a_chat_completion_with_the_schema_at_low_effort(api):
    api.answers.append((200, chat_answer('{"choice": 1, "confidence": 0.9, "is_song": true, "reason": "x"}')))
    assert OpenRouterModel('google/gemini-3.8-flash').json('system', 'prompt', CHOOSE_SCHEMA)['choice'] == 1
    call = api.calls[0]
    assert call['url'] == 'https://openrouter.ai/api/v1/chat/completions'
    assert call['headers'] == {'Authorization': 'Bearer or-key'}
    assert call['body']['model'] == 'google/gemini-3.8-flash' and call['body']['reasoning'] == {'effort': 'low'}
    assert call['body']['response_format'] == {
        'type': 'json_schema', 'json_schema': {'name': 'answer', 'strict': True, 'schema': CHOOSE_SCHEMA}}
    assert [m['role'] for m in call['body']['messages']] == ['system', 'user']


def test_a_cut_answer_is_an_error_and_a_busy_openrouter_is_asked_again(api):
    api.answers.append((200, chat_answer('{"choi', 'length')))
    with pytest.raises(LanguageModelError):
        OpenRouterModel('m').json('system', 'prompt', CHOOSE_SCHEMA)
    api.answers.extend([(429, 'slow down'), (503, 'down'), (200, chat_answer('{"choice": 0}'))])
    assert OpenRouterModel('m').json('system', 'prompt', CHOOSE_SCHEMA) == {'choice': 0}


def test_transcription_sends_the_whole_mix_as_a_small_mp3_and_asks_for_word_times(api, tmp_path, monkeypatch):
    made = []

    def speech_mp3(source, target, speed):
        made.append((target.name, speed))
        target.write_bytes(b'mp3 bytes')
        return target

    monkeypatch.setattr(audio, 'speech_mp3', speech_mp3)
    source = tmp_path / 'audio.webm'
    source.write_bytes(b'webm')
    api.answers.append((200, {'text': ' Har, har ', 'usage': {'seconds': 200, 'cost': 0.0056},
                              'words': [{'word': 'Har,', 'start': 1.0, 'end': 1.4}, {'word': 'har', 'start': 1.5, 'end': None}]}))
    transcript = Listener('microsoft/mai-transcribe-2.5', speed=1.5).transcribe(source, 'ro')
    assert transcript.text == 'Har, har' and transcript.language == 'ro'
    # Heard 1.5 times faster: its times scaled back to the recording's; a word without its time is left out.
    assert transcript.words == ((1.5, pytest.approx(2.1), 'Har,'),)
    body = api.calls[0]['body']
    assert api.calls[0]['url'] == 'https://openrouter.ai/api/v1/audio/transcriptions'
    assert body['model'] == 'microsoft/mai-transcribe-2.5' and body['language'] == 'ro'
    assert body['response_format'] == 'verbose_json' and body['timestamp_granularities'] == ['word']
    assert body['input_audio'] == {'data': base64.b64encode(b'mp3 bytes').decode(), 'format': 'mp3'}
    assert made == [('audio-speech.mp3', 1.5)]


def test_openrouter_out_of_credits_puts_the_song_back_and_a_rejected_request_fails_it(api, tmp_path, monkeypatch):
    monkeypatch.setattr(audio, 'speech_mp3', lambda source, target, speed: target.write_bytes(b'x') and target)
    source = tmp_path / 'audio.webm'
    source.write_bytes(b'webm')
    listener = Listener('microsoft/mai-transcribe-2.5')
    api.answers.extend([(402, 'Insufficient credits')] * openrouter.ATTEMPTS)
    with pytest.raises(TranscriptionUnavailable):
        listener.transcribe(source, 'ro')
    api.answers.append((400, json.dumps({'error': 'bad audio'})))
    with pytest.raises(RuntimeError):
        listener.transcribe(source, 'ro')


def test_the_check_reads_the_keys_credit_left(api):
    api.answers.append((200, {'data': {'label': 'sk-or-v1-abc...123', 'limit_remaining': 12.5}}))
    assert check() == 'key sk-or-v1-abc...123, $12.50 left'
    assert api.calls[0]['url'] == 'https://openrouter.ai/api/v1/key' and api.calls[0]['body'] is None
