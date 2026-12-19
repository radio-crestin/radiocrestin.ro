"""Static files are served by the app, named by their content and compressed, so a browser fetches each one once.

They came from the object storage before: uncompressed, without Cache-Control and 0.3-14 s each, so an admin page
took 4-26 s to open in a browser with an empty cache (T-041)."""
import gzip
import re
import tempfile
from pathlib import Path

from django.core.management import call_command
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, override_settings
from whitenoise.middleware import WhiteNoiseMiddleware

from superapp.apps.storage.config import StaticFilesStorage, StorageConfig

STYLESHEET = 'body { background: url("pattern.png"); }\n@font-face { src: url("gone.eot"); }\n' * 50


class StaticFilesTests(SimpleTestCase):
    def setUp(self):
        self.source = Path(tempfile.mkdtemp())
        self.root = Path(tempfile.mkdtemp())
        (self.source / 'app.css').write_text(STYLESHEET)
        (self.source / 'pattern.png').write_bytes(b'\x89PNG not really')
        self.settings = override_settings(
            STATIC_URL='/static/',
            STATIC_ROOT=str(self.root),
            STATICFILES_DIRS=[str(self.source)],
            STATICFILES_FINDERS=['django.contrib.staticfiles.finders.FileSystemFinder'],
            STORAGES={'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
                      'staticfiles': StorageConfig.get_static_storage_config()},
        )
        self.settings.enable()
        self.addCleanup(self.settings.disable)

    def collect(self):
        call_command('collectstatic', interactive=False, verbosity=0)
        return StaticFilesStorage()

    def test_every_environment_serves_static_files_from_the_app(self):
        self.assertEqual(StorageConfig.get_static_storage_config()['BACKEND'],
                         'superapp.apps.storage.config.StaticFilesStorage')
        self.assertEqual(StorageConfig.get_static_url(), '/static/')

    def test_pages_name_a_copy_named_by_its_content(self):
        url = self.collect().url('app.css')
        self.assertRegex(url, r'^/static/app\.[0-9a-f]{12}\.css$')

    def test_a_reference_to_a_missing_file_does_not_fail_the_build(self):
        storage = self.collect()
        hashed = (self.root / storage.stored_name('app.css')).read_text()
        self.assertIn('url("gone.eot")', hashed)  # left as written
        self.assertRegex(hashed, r'url\("pattern\.[0-9a-f]{12}\.png"\)')  # pointed at the hashed copy

    def test_the_hashed_copy_is_sent_compressed_and_cached_for_good(self):
        url = self.collect().url('app.css')
        middleware = WhiteNoiseMiddleware(lambda request: HttpResponse(status=404))
        response = middleware(RequestFactory().get(url, HTTP_ACCEPT_ENCODING='gzip'))
        self.assertEqual(response.status_code, 200)
        self.assertIn('immutable', response['Cache-Control'])
        self.assertEqual(response['Content-Encoding'], 'gzip')
        body = b''.join(response.streaming_content)
        self.assertEqual(gzip.decompress(body).decode(), (self.root / url.removeprefix('/static/')).read_text())
        response.close()

    def test_without_a_collected_manifest_a_file_keeps_its_name(self):
        self.assertEqual(StaticFilesStorage().url('app.css'), '/static/app.css')
        self.assertFalse(re.search(r'[0-9a-f]{12}', StaticFilesStorage().url('admin_portal/theme/ui.css')))
