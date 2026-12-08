"""The worker's settings come from backend/.env, under the variables already set."""
import os

from lyrics_worker.config import load_env_file


def test_settings_load_from_the_env_file_without_overriding_the_environment(tmp_path, monkeypatch):
    env = tmp_path / '.env'
    env.write_text('# The small model\nLLM_PROVIDER=gemini\nGEMINI_API_KEY="abc"\n\nWORKER_NAME=from-file\nEMPTY=\n')
    monkeypatch.setenv('WORKER_NAME', 'from-environment')
    for name in ('LLM_PROVIDER', 'GEMINI_API_KEY', 'EMPTY'):
        monkeypatch.delenv(name, raising=False)
    load_env_file(env)
    assert (os.environ['LLM_PROVIDER'], os.environ['GEMINI_API_KEY']) == ('gemini', 'abc')
    assert os.environ['WORKER_NAME'] == 'from-environment' and 'EMPTY' not in os.environ


def test_no_file_changes_nothing(tmp_path, monkeypatch):
    monkeypatch.delenv('LLM_PROVIDER', raising=False)
    load_env_file(tmp_path / 'missing.env')
    assert 'LLM_PROVIDER' not in os.environ
