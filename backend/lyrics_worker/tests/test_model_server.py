"""The model server's API (lyrics_models.server) with stand-in models, and how the aligner turns
lines into letters and back into times (with stand-in frames, no model)."""
import io
import json
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip('fastapi')
soundfile = pytest.importorskip('soundfile')
from fastapi.testclient import TestClient  # noqa: E402

from lyrics_models.alignment import LineAligner, Span  # noqa: E402
from lyrics_models.server import Models, create_app  # noqa: E402


class FakeSeparator:
    model_filename = 'roformer.ckpt'

    def vocals(self, mix, folder):
        path = folder / 'vocals.flac'
        path.write_bytes(b'vocals of ' + mix.read_bytes())
        return path


class FakeAligner:
    model_name = 'mms'

    def __init__(self):
        self.calls = []

    def align(self, lines, samples, language):
        self.calls.append((lines, len(samples), language))
        return [Span(0.5, 1.25), None], -0.4


class FakeTranscriber:
    model_name = 'Qwen/Qwen3-ASR-1.7B'

    def transcribe(self, wav, context, language):
        return f'{language}: {context}'


def client(transcriber=FakeTranscriber(), aligner=None) -> TestClient:
    return TestClient(create_app(Models(FakeSeparator(), aligner or FakeAligner(), transcriber, 'mps')))


def wav(rate=16000, channels=1, seconds=1.0) -> bytes:
    buffer = io.BytesIO()
    soundfile.write(buffer, np.zeros((int(rate * seconds), channels), dtype='float32'), rate, format='WAV')
    return buffer.getvalue()


def test_the_vocals_come_back_as_flac():
    response = client().post('/vocals', files={'file': ('mix.flac', b'song')})
    assert response.status_code == 200 and response.content == b'vocals of song'
    assert response.headers['content-type'] == 'audio/flac'


def test_lines_are_aligned_on_16_khz_mono_and_a_line_without_letters_has_no_span():
    aligner = FakeAligner()
    response = client(aligner=aligner).post('/align', files={'file': ('speech.wav', wav())},
                                            data={'lines': json.dumps(['Har, har', '...']), 'language': 'ro'})
    assert response.json() == {'lines': [{'start': 0.5, 'end': 1.25}, None], 'score': -0.4}
    assert aligner.calls == [(['Har, har', '...'], 16000, 'ro')]


@pytest.mark.parametrize('audio, fields', [
    (wav(rate=44100, channels=2), {'lines': '["Har"]', 'language': 'ro'}),
    (wav(), {'lines': '["Har"]', 'language': 'fr'}),
    (wav(), {'lines': '{"Har": 1}', 'language': 'ro'}),
])
def test_alignment_refuses_what_it_cannot_read(audio, fields):
    response = client().post('/align', files={'file': ('speech.wav', audio)}, data=fields)
    assert response.status_code == 400


def test_the_transcription_answers_openais_api_as_vllm_does():
    api = client()
    fields = {'model': 'Qwen/Qwen3-ASR-1.7B', 'language': 'ro', 'prompt': 'Păstorul meu'}
    response = api.post('/v1/audio/transcriptions', files={'file': ('speech.wav', wav())}, data=fields)
    assert response.json() == {'text': 'ro: Păstorul meu'}
    response = api.post('/v1/audio/transcriptions', files={'file': ('speech.wav', wav())},
                        data={**fields, 'response_format': 'text'})
    assert response.text == 'ro: Păstorul meu'
    assert api.get('/v1/models').json()['data'][0]['id'] == 'Qwen/Qwen3-ASR-1.7B'
    assert api.get('/health').json() == {'ready': True, 'device': 'mps', 'separator': 'roformer.ckpt',
                                         'aligner': 'mms', 'transcription': 'Qwen/Qwen3-ASR-1.7B'}


def test_where_vllm_transcribes_this_server_does_not():
    response = client(transcriber=None).post('/v1/audio/transcriptions', files={'file': ('speech.wav', wav())})
    assert response.status_code == 404 and client(transcriber=None).get('/v1/models').json()['data'] == []


def test_the_aligner_times_each_line_by_its_first_and_last_letter():
    # MMS's letters: blank 0, word delimiter 1, a 2, b 3. "ab" said at frames 10-11, "b a" at 40 and 60.
    vocabulary = {'<pad>': 0, '|': 1, 'a': 2, 'b': 3}
    tokenizer = SimpleNamespace(get_vocab=lambda: vocabulary, word_delimiter_token='|', pad_token_id=0)
    said = {10: 2, 11: 3, 25: 1, 40: 3, 50: 1, 60: 2}
    probs = np.full((100, 4), 0.01)
    for frame in range(100):
        probs[frame, said.get(frame, 0)] = 0.97
    aligner = LineAligner('mms', 'cpu')
    aligner._use = lambda language: (SimpleNamespace(tokenizer=tokenizer), None)
    aligner._log_probs = lambda model, samples: np.log(probs)
    spans, score = aligner.align(['AB', '...', 'b a'], np.zeros(16000, dtype=np.float32), 'ro')
    assert spans == [Span(0.2, 0.24), None, Span(0.8, 1.22)] and score > -0.1
