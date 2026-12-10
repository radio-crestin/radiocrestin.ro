from django.test import SimpleTestCase, override_settings

from superapp.apps.backups.storage import PrivateBackupStorage

PRIVATE_BUCKET = {
    'access_key': 'test', 'secret_key': 'test', 'bucket_name': 'private-bucket',
    'endpoint_url': 'https://fsn1.objects.example.com', 'region_name': 'fsn1', 'signature_version': 's3v4',
    'addressing_style': 'path', 'location': 'backups/',
}


class BackupStorageTests(SimpleTestCase):
    """Backup archives are downloaded through signed links to the private bucket, never through the public CDN."""

    @override_settings(AWS_S3_CUSTOM_DOMAIN='cdn.example.com', AWS_S3_ADDRESSING_STYLE='virtual',
                       S3_BACKUPS=PRIVATE_BUCKET)
    def test_a_download_link_is_signed_and_points_to_the_private_bucket(self):
        url = PrivateBackupStorage().url('backups/backup.zip')
        self.assertTrue(
            url.startswith('https://fsn1.objects.example.com/private-bucket/backups/backups/backup.zip?'), url)
        self.assertIn('X-Amz-Signature=', url)
