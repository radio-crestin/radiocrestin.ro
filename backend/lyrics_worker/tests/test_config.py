"""The worker's settings come from backend/.env, under the variables already set, and nothing else
from it: the file also holds the backend's secrets."""
import os
import re
from pathlib import Path

from lyrics_worker.config import WORKER_SETTINGS, load_env_file

WORKER = Path(__file__).resolve().parents[1]


def test_settings_load_from_the_env_file_without_overriding_the_environment(tmp_path, monkeypatch):
    env = tmp_path / '.env'
    env.write_text('# The small model\nLLM_PROVIDER=gemini\nGEMINI_API_KEY="abc"\n\nWORKER_NAME=from-file\nANTHROPIC_API_KEY=\n'
                   'DATABASE_URL=postgres://backend-secret\n')
    monkeypatch.setenv('WORKER_NAME', 'from-environment')
    for name in ('LLM_PROVIDER', 'GEMINI_API_KEY', 'ANTHROPIC_API_KEY', 'DATABASE_URL'):
        monkeypatch.delenv(name, raising=False)
    load_env_file(env)
    assert (os.environ['LLM_PROVIDER'], os.environ['GEMINI_API_KEY']) == ('gemini', 'abc')
    assert os.environ['WORKER_NAME'] == 'from-environment' and 'ANTHROPIC_API_KEY' not in os.environ
    assert 'DATABASE_URL' not in os.environ


def test_no_file_changes_nothing(tmp_path, monkeypatch):
    monkeypatch.delenv('LLM_PROVIDER', raising=False)
    load_env_file(tmp_path / 'missing.env')
    assert 'LLM_PROVIDER' not in os.environ


def test_every_setting_the_worker_reads_is_one_it_may_load_and_the_container_gets():
    source = '\n'.join(path.read_text() for path in (WORKER / 'lyrics_worker').glob('*.py'))
    read = set(re.findall(r"(?:environ\.get|_int|_float|_bool)\('([A-Z_]+)'", source))
    assert read <= WORKER_SETTINGS
    compose = (WORKER / 'docker-compose.yaml').read_text()
    passed = set(re.findall(r'^\s+- ([A-Z_]+)(?:=|$)', compose, re.MULTILINE))
    assert passed == WORKER_SETTINGS and not re.search(r'^\s+env_file:', compose, re.MULTILINE)
