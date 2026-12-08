"""OpenRouter: the small model's questions and transcription, as sent and as read back."""
import base64
import json
from types import SimpleNamespace

import pytest

from lyrics_worker import audio, openrouter
from lyrics_worker.llm import CHOOSE_SCHEMA, LanguageModelError, OpenRouterModel
from lyrics_worker.models import ModelsUnavailable, OpenRouterSpeech, RemoteModels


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


def test_transcription_sends_the_whole_mix_as_a_small_mp3_in_the_songs_language(api, tmp_path, monkeypatch):
    made = []

    def speech_mp3(source, target):
        made.append(target.name)
        target.write_bytes(b'mp3 bytes')
        return target

    monkeypatch.setattr(audio, 'speech_mp3', speech_mp3)
    source = tmp_path / 'audio.webm'
    source.write_bytes(b'webm')
    api.answers.append((200, {'text': ' Har, har, minunat har ', 'usage': {'seconds': 200, 'cost': 0.0056}}))
    models = RemoteModels('http://models', 'http://asr/v1', 'microsoft/mai-transcribe-2.5',
                          OpenRouterSpeech('microsoft/mai-transcribe-2.5'))
    assert models.hears_the_mix
    transcript = models.transcribe(source, 'Har - Elim', 'ro')
    assert transcript.text == 'Har, har, minunat har' and transcript.language == 'ro'
    body = api.calls[0]['body']
    assert api.calls[0]['url'] == 'https://openrouter.ai/api/v1/audio/transcriptions'
    assert body['model'] == 'microsoft/mai-transcribe-2.5' and body['language'] == 'ro'
    assert body['input_audio'] == {'data': base64.b64encode(b'mp3 bytes').decode(), 'format': 'mp3'}
    assert made == ['audio-speech.mp3']


def test_with_word_times_each_word_comes_with_its_time(api, tmp_path, monkeypatch):
    monkeypatch.setattr(audio, 'speech_mp3', lambda source, target: target.write_bytes(b'x') and target)
    source = tmp_path / 'audio.webm'
    source.write_bytes(b'webm')
    api.answers.append((200, {'text': 'Har har', 'words': [{'word': 'Har', 'start': 1.0, 'end': 1.4},
                                                           {'word': 'har', 'start': 1.5, 'end': None}]}))
    transcript = OpenRouterSpeech('microsoft/mai-transcribe-2.5', words=True).transcribe(source, 'ro')
    body = api.calls[0]['body']
    assert body['response_format'] == 'verbose_json' and body['timestamp_granularities'] == ['word']
    assert transcript.words == ((1.0, 1.4, 'Har'),)


def test_openrouter_out_of_credits_puts_the_song_back_and_a_rejected_request_fails_it(api, tmp_path, monkeypatch):
    monkeypatch.setattr(audio, 'speech_mp3', lambda source, target: target.write_bytes(b'x') and target)
    source = tmp_path / 'audio.webm'
    source.write_bytes(b'webm')
    speech = OpenRouterSpeech('microsoft/mai-transcribe-2.5')
    api.answers.extend([(402, 'Insufficient credits')] * openrouter.ATTEMPTS)
    with pytest.raises(ModelsUnavailable):
        speech.transcribe(source, 'ro')
    api.answers.append((400, json.dumps({'error': 'bad audio'})))
    with pytest.raises(RuntimeError):
        speech.transcribe(source, 'ro')
