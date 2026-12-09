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


def test_each_job_has_the_model_the_bench_chose_unless_a_setting_names_another():
    from dataclasses import replace
    from lyrics_worker.config import Settings
    settings = Settings(backend_url='', worker_key='', worker_name='w')
    chosen = {job: settings.job_model_name(job) for job in ('pick', 'copy', 'arrange', 'tidy', 'describe')}
    assert chosen == {'pick': 'z-ai/glm-5.3-flash:floor', 'copy': 'z-ai/glm-5.3-flash:floor',
                      'arrange': 'z-ai/glm-5.3-flash:floor', 'tidy': 'google/gemini-3.8-flash:floor',
                      'describe': 'google/gemini-3.8-flash:floor'}
    # LLM_MODEL answers every job without its own setting; a job's own setting wins.
    one = replace(settings, llm_model='openai/gpt-6-luna:floor', describe_model='google/gemini-3.8-flash:floor')
    assert one.job_model_name('pick') == 'openai/gpt-6-luna:floor'
    assert one.job_model_name('describe') == 'google/gemini-3.8-flash:floor'
    # Another provider's API serves only its own models.
    assert replace(settings, llm_provider='gemini').job_model_name('pick') == 'gemini-3.8-flash'
