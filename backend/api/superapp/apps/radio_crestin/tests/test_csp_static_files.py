"""The admin's Content Security Policy as production's settings make it: static files from the site itself, even with
the public bucket configured (it holds uploads; static files from it took seconds each, T-041)."""
import json
import os
import subprocess
import sys
from pathlib import Path

from django.test import SimpleTestCase

API_DIR = Path(__file__).resolve().parents[4]
PRODUCTION_STORAGE = {
    'DEBUG': 'False',
    'AWS_PUBLIC_ACCESS_KEY_ID': 'key',
    'AWS_PUBLIC_SECRET_ACCESS_KEY': 'secret',
    'AWS_PUBLIC_ENDPOINT_URL': 'https://objects.example.test',
    'AWS_PUBLIC_STORAGE_BUCKET_NAME': 'admin-public',
}
PRINT_POLICY = (
    'import django, json; django.setup(); from django.conf import settings; '
    'print(json.dumps({"static_url": settings.STATIC_URL, "storage": settings.STORAGES["staticfiles"]["BACKEND"], '
    '"csp": {k: [str(v) for v in vs] for k, vs in settings.SECURE_CSP.items()}}))'
)


def policy_with(environment):
    env = {**os.environ, **environment, 'DJANGO_SETTINGS_MODULE': 'superapp.settings', 'SECRET_KEY': 'test'}
    output = subprocess.run([sys.executable, '-W', 'ignore', '-c', PRINT_POLICY], cwd=API_DIR, env=env,
                            capture_output=True, text=True, check=True).stdout
    return json.loads(output.strip().splitlines()[-1])


class StaticFilesPolicyTests(SimpleTestCase):
    def test_static_files_come_from_the_site_not_the_bucket(self):
        result = policy_with(PRODUCTION_STORAGE)
        self.assertEqual(result['static_url'], '/static/')
        self.assertEqual(result['storage'], 'superapp.apps.storage.config.StaticFilesStorage')
        for directive in ('script-src', 'style-src', 'font-src'):
            self.assertFalse([source for source in result['csp'][directive] if 'objects.example.test' in source],
                             directive)

    def test_previews_play_from_https_hosts(self):
        # Site-wide: media from https hosts, fetches only from the site. A page that checks a stream address adds
        # https fetches and blob: media for hls.js itself (radio_crestin/widgets/stream.py, stream_check_policy).
        csp = policy_with(PRODUCTION_STORAGE)['csp']
        self.assertEqual(csp['media-src'], ["'self'", 'https:'])
        self.assertNotIn('https:', csp['connect-src'])
        self.assertEqual(csp['worker-src'], ["'self'"])  # hls.js runs without its blob: worker

    def test_static_files_from_the_site_add_no_source(self):
        result = policy_with({'DEBUG': 'False', 'AWS_PUBLIC_ACCESS_KEY_ID': ''})
        self.assertEqual(result['static_url'], '/static/')
        self.assertEqual(result['csp']['script-src'], ["'self'", '<CSP_NONCE_SENTINEL>'])  # Django's CSP.NONCE
