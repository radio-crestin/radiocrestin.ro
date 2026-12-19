import logging

from django.conf import settings
from django.utils.translation import gettext_lazy as _
from storages.backends.s3boto3 import S3Boto3Storage

logger = logging.getLogger(__name__)

# Keys of settings.S3_BACKUPS passed to S3Boto3Storage; empty values are ignored
S3_BACKUPS_OPTIONS = (
    "access_key",
    "secret_key",
    "bucket_name",
    "endpoint_url",
    "region_name",
    "signature_version",
    "addressing_style",
    "custom_domain",
    "location",
)


class PrivateBackupStorage(S3Boto3Storage):
    """
    Private S3 storage for backup and restore archives.

    By default it uses the project's AWS_* settings. Set S3_BACKUPS to keep backups in their own bucket with
    their own credentials, e.g.:

        S3_BACKUPS = {
            "access_key": environ.get("S3_BACKUPS_ACCESS_KEY", ""),
            "secret_key": environ.get("S3_BACKUPS_SECRET_KEY", ""),
            "bucket_name": environ.get("S3_BACKUPS_BUCKET_NAME", ""),
            "endpoint_url": environ.get("S3_BACKUPS_ENDPOINT_URL", ""),
        }
    """

    default_acl = "private"
    # Always sign download URLs, even when the project sets AWS_QUERYSTRING_AUTH = False for a public bucket
    querystring_auth = True
    # Nor through the project's AWS_S3_CUSTOM_DOMAIN (its public CDN): links there are never signed. S3_BACKUPS can
    # still name a domain of the backups' own.
    custom_domain = None
    file_overwrite = False

    def __init__(self, **kwargs):
        s3_backups = getattr(settings, "S3_BACKUPS", None) or {}
        for key in S3_BACKUPS_OPTIONS:
            if s3_backups.get(key):
                kwargs.setdefault(key, s3_backups[key])
        super().__init__(**kwargs)


STORAGE_NOT_CONFIGURED_MESSAGE = _(
    "Backup storage is not configured: set S3_BACKUPS (or the project's AWS_* settings) with a bucket name. "
    "Until then backups and restores cannot run and archives cannot be downloaded."
)


def is_backup_storage_configured(storage=None):
    """
    True when the backup storage has a bucket to write to. A fresh project without S3 settings has none: the admin
    then shows a notice instead of signing download URLs (which raised and answered 500) and refuses to start backups
    and restores that could only fail.

    Checks the storage the archives really use (Backup.file's), or the given one.
    """
    try:
        if storage is None:
            from superapp.apps.backups.models.backup import Backup

            storage = Backup._meta.get_field("file").storage
        return bool(getattr(storage, "bucket_name", None))
    except Exception:
        logger.exception("Could not read the backup storage configuration")
        return False
