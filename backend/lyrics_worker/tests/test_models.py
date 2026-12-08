"""The worker asks the model servers over HTTP: what it sends, and what it makes of their answers."""
import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from lyrics_worker import audio
from lyrics_worker.models import ModelsUnavailable, RemoteModels, TimedLine


class FakeServer:
    """Answers each path with its canned (status, body); keeps each request's path and body."""

    def __init__(self, answers: dict):
        self.answers, self.requests = answers, []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                server.requests.append((self.path, self.rfile.read(int(self.headers['Content-Length']))))
                status, body = server.answers[self.path]
                self.send_response(status)
                self.end_headers()
                self.wfile.write(body if isinstance(body, bytes) else json.dumps(body).encode())

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.url = f'http://127.0.0.1:{self.http.server_port}'

    def body(self, path: str) -> bytes:
        return next(body for requested, body in self.requests if requested == path)


@pytest.fixture
def conversions(monkeypatch):
    """ffmpeg's conversions, as copies: the files' names say what the servers were sent."""
    made = []

    def convert(source, target, rate=audio.SPEECH_RATE, channels=1):
        made.append((target.name, rate, channels))
        target.write_bytes(source.read_bytes())
        return target
    monkeypatch.setattr(audio, 'convert', convert)
    return made


@pytest.fixture
def server():
    servers = []

    def start(answers):
        servers.append(FakeServer(answers))
        return servers[-1]
    yield start
    for fake in servers:
        fake.http.shutdown()


def models(fake) -> RemoteModels:
    return RemoteModels(fake.url, f'{fake.url}/v1', 'Qwen/Qwen3-ASR-1.7B')


def test_the_vocals_are_separated_from_lossless_stereo_and_come_back_as_a_file(tmp_path, server, conversions):
    fake = server({'/vocals': (200, b'fLaC vocals')})
    song = tmp_path / 'audio.m4a'
    song.write_bytes(b'm4a')
    vocals = models(fake).vocals(song, tmp_path)
    assert vocals.read_bytes() == b'fLaC vocals' and conversions == [('mix.flac', 44100, 2)]
    assert b'filename="mix.flac"' in fake.body('/vocals')


def test_the_transcription_is_asked_as_openai_and_vllm_take_it(tmp_path, server, conversions):
    fake = server({'/v1/audio/transcriptions': (200, {'text': ' Doamne, ești Păstorul meu '})})
    vocals = tmp_path / 'vocals.flac'
    vocals.write_bytes(b'flac')
    transcript = models(fake).transcribe(vocals, 'Păstorul meu - Carmen Prodan', 'ro')
    assert (transcript.text, transcript.language) == ('Doamne, ești Păstorul meu', 'ro')
    body = fake.body('/v1/audio/transcriptions')
    for field, value in (('model', 'Qwen/Qwen3-ASR-1.7B'), ('language', 'ro'), ('response_format', 'json'),
                         ('prompt', 'Păstorul meu - Carmen Prodan')):
        assert f'name="{field}"\r\n\r\n{value}\r\n'.encode() in body
    assert conversions == [('vocals-16k.wav', 16000, 1)]


def test_aligned_spans_time_the_lines_they_were_sent_for(tmp_path, server, conversions):
    fake = server({'/align': (200, {'lines': [{'start': 1.0, 'end': 2.5}, None, {'start': 3.0, 'end': 4.0}],
                                     'score': -0.8})})
    vocals = tmp_path / 'vocals.flac'
    vocals.write_bytes(b'flac')
    remote = models(fake)
    alignment = remote.align(['Har, har', '...', 'Minunat har'], vocals, 'ro')
    assert alignment.lines == [TimedLine(1.0, 2.5, 'Har, har'), TimedLine(3.0, 4.0, 'Minunat har')]
    assert alignment.score == -0.8
    assert json.dumps(['Har, har', '...', 'Minunat har']).encode() in fake.body('/align')
    remote.align(['Har'], vocals, 'ro')
    assert conversions == [('vocals-16k.wav', 16000, 1)]       # the speech audio is made once


def test_lines_the_audio_is_too_short_for_are_not_aligned(tmp_path, server, conversions):
    fake = server({'/align': (200, {'lines': None, 'score': None})})
    vocals = tmp_path / 'vocals.flac'
    vocals.write_bytes(b'flac')
    assert models(fake).align(['Har'], vocals, 'ro') is None


def test_a_server_that_is_down_or_restarting_is_unavailable_and_an_error_is_the_songs(tmp_path, server, conversions):
    vocals = tmp_path / 'vocals.flac'
    vocals.write_bytes(b'flac')
    with socket.socket() as unused:
        unused.bind(('127.0.0.1', 0))
        port = unused.getsockname()[1]
    with pytest.raises(ModelsUnavailable):
        RemoteModels(f'http://127.0.0.1:{port}', f'http://127.0.0.1:{port}/v1', 'm').align(['Har'], vocals, 'ro')
    fake = server({'/align': (503, {'error': 'loading'}), '/vocals': (400, {'detail': 'not audio'})})
    with pytest.raises(ModelsUnavailable):
        models(fake).align(['Har'], vocals, 'ro')
    with pytest.raises(RuntimeError, match='HTTP 400'):
        models(fake).vocals(vocals, tmp_path)
