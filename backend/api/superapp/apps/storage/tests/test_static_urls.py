"""Static files from the bucket carry their content's version, so browsers fetch a changed file again."""
from unittest.mock import patch

from django.test import SimpleTestCase

from superapp.apps.admin_portal.ui.assets import version
from superapp.apps.storage.config import StaticS3Storage, content_version

BUCKET = {
    'AWS_PUBLIC_ACCESS_KEY_ID': 'key',
    'AWS_PUBLIC_SECRET_ACCESS_KEY': 'secret',
    'AWS_PUBLIC_ENDPOINT_URL': 'https://objects.example.test',
    'AWS_PUBLIC_STORAGE_BUCKET_NAME': 'admin-public',
}


class StaticUrlVersionTests(SimpleTestCase):
    def setUp(self):
        self.env = patch.dict('os.environ', BUCKET)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.storage = StaticS3Storage()

    def test_a_file_in_the_image_carries_its_content_hash(self):
        url = self.storage.url('unfold/js/app.js')
        self.assertTrue(url.startswith('https://objects.example.test/admin-public/static/unfold/js/app.js?v='), url)
        self.assertEqual(url.rsplit('v=', 1)[1], version('unfold/js/app.js'))
        self.assertEqual(len(content_version('unfold/js/app.js')), 12)

    def test_a_name_without_a_file_stays_as_it_is(self):
        self.assertEqual(self.storage.url('not/there.js'),
                         'https://objects.example.test/admin-public/static/not/there.js')

    def test_the_themes_own_version_is_not_added_twice(self):
        from django.test import override_settings
        with override_settings(STORAGES={'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
                                         'staticfiles': {'BACKEND': 'superapp.apps.storage.config.StaticS3Storage'}}):
            from superapp.apps.admin_portal.ui.assets import versioned
            url = versioned('admin_portal/theme/ui.js')
        self.assertEqual(url.count('v='), 1, url)
