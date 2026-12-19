"""
Storage configuration for different storage types.
Provides centralized configuration for private, public, and static file storage.
"""
from os import environ
from django.core.files.storage import FileSystemStorage
from storages.backends.s3 import S3Storage
from whitenoise.storage import CompressedManifestStaticFilesStorage


def get_public_storage():
    """
    Returns the appropriate storage for public files based on environment configuration.
    Uses PublicS3Storage if AWS_PUBLIC_ACCESS_KEY_ID is configured, otherwise FileSystemStorage.
    """
    if environ.get("AWS_PUBLIC_ACCESS_KEY_ID") and environ.get("AWS_PUBLIC_STORAGE_BUCKET_NAME"):
        return PublicS3Storage()
    return FileSystemStorage(location='media/public', base_url='/media/public/')


def get_private_storage():
    """
    Returns the appropriate storage for private files based on environment configuration.
    Uses PrivateS3Storage if AWS_PRIVATE_ACCESS_KEY_ID is configured, otherwise FileSystemStorage.
    """
    if environ.get("AWS_PRIVATE_ACCESS_KEY_ID") and environ.get("AWS_PRIVATE_STORAGE_BUCKET_NAME"):
        return PrivateS3Storage()
    return FileSystemStorage(location='media/private', base_url='/media/private/')


class PrivateS3Storage(S3Storage):
    """Custom S3 storage for private files."""
    
    @property
    def access_key(self):
        return environ.get("AWS_PRIVATE_ACCESS_KEY_ID")
    
    @property
    def secret_key(self):
        return environ.get("AWS_PRIVATE_SECRET_ACCESS_KEY")
    
    @property
    def bucket_name(self):
        return environ.get("AWS_PRIVATE_STORAGE_BUCKET_NAME")
    
    @property
    def endpoint_url(self):
        return environ.get("AWS_PRIVATE_ENDPOINT_URL")
    
    @property
    def region_name(self):
        return environ.get("AWS_PRIVATE_S3_REGION_NAME", "fsn1")
    
    @property
    def signature_version(self):
        return environ.get("AWS_PRIVATE_S3_SIGNATURE_VERSION", "s3v4")
    
    @property
    def addressing_style(self):
        return "path"
    
    @property
    def use_ssl(self):
        return environ.get("AWS_PRIVATE_USE_SSL", "True").lower() == "true"
    
    @property
    def custom_domain(self):
        return None
    
    @property
    def location(self):
        return environ.get("AWS_PRIVATE_LOCATION", "private/")
    
    @property
    def querystring_auth(self):
        return True
    
    @property
    def default_acl(self):
        return "private"


class PublicS3Storage(S3Storage):
    """Custom S3 storage for public files."""
    
    @property
    def access_key(self):
        return environ.get("AWS_PUBLIC_ACCESS_KEY_ID")
    
    @property
    def secret_key(self):
        return environ.get("AWS_PUBLIC_SECRET_ACCESS_KEY")
    
    @property
    def bucket_name(self):
        return environ.get("AWS_PUBLIC_STORAGE_BUCKET_NAME")
    
    @property
    def endpoint_url(self):
        return environ.get("AWS_PUBLIC_ENDPOINT_URL")
    
    @property
    def region_name(self):
        return environ.get("AWS_PUBLIC_S3_REGION_NAME", "fsn1")
    
    @property
    def signature_version(self):
        return environ.get("AWS_PUBLIC_S3_SIGNATURE_VERSION", "s3v4")
    
    @property
    def addressing_style(self):
        return "path"
    
    @property
    def use_ssl(self):
        return environ.get("AWS_PUBLIC_USE_SSL", "True").lower() == "true"
    
    @property
    def custom_domain(self):
        return None
    
    @property
    def location(self):
        return environ.get("AWS_PUBLIC_LOCATION", "public/")
    
    @property
    def querystring_auth(self):
        return False
    
    @property
    def default_acl(self):
        return "public-read"


class StaticFilesStorage(CompressedManifestStaticFilesStorage):
    """The image's static files, served by the app itself (WhiteNoise), never from a bucket.

    The build's collectstatic gives every file a copy named by its content's hash, with gzip and brotli copies: pages
    name the hashed copies, which WhiteNoise sends with a year's Cache-Control (immutable), so a browser fetches a
    file once per release. The admin's files came from the object storage before: uncompressed, without
    Cache-Control and 0.3-14 s each, which made every admin page take seconds to open.
    """

    manifest_strict = False

    def hashed_name(self, name, content=None, filename=None):
        """A stylesheet that points to a file nobody ships (a vendored font-awesome's old .eot) keeps the reference
        as it is written, instead of failing the build."""
        try:
            return super().hashed_name(name, content, filename)
        except ValueError:
            return name

    def stored_name(self, name):
        """Without a collected manifest (tests, a checkout that never ran collectstatic) a file keeps its own name."""
        if not self.hashed_files:
            return name
        return super().stored_name(name)


class StorageConfig:
    """
    Centralized storage configuration handling private, public, and static file storage.
    """

    @staticmethod
    def get_private_storage_config():
        """Get private storage configuration."""
        if environ.get("AWS_PRIVATE_ACCESS_KEY_ID"):
            return {
                "BACKEND": "superapp.apps.storage.config.PrivateS3Storage",
                "OPTIONS": {},
            }
        else:
            return {
                "BACKEND": "django.core.files.storage.FileSystemStorage",
                "OPTIONS": {},
            }

    @staticmethod
    def get_public_storage_config():
        """Get public storage configuration."""
        if environ.get("AWS_PUBLIC_ACCESS_KEY_ID"):
            return {
                "BACKEND": "superapp.apps.storage.config.PublicS3Storage",
                "OPTIONS": {},
            }
        else:
            return {
                "BACKEND": "django.core.files.storage.FileSystemStorage",
                "OPTIONS": {},
            }

    @staticmethod
    def get_static_storage_config():
        """Static files are the image's own, served by the app (StaticFilesStorage), in every environment."""
        return {
            "BACKEND": "superapp.apps.storage.config.StaticFilesStorage",
            "OPTIONS": {},
        }

    @staticmethod
    def get_storage_settings():
        """Get complete storage settings configuration."""
        return {
            'default': StorageConfig.get_private_storage_config(),
            'private': StorageConfig.get_private_storage_config(),
            'public': StorageConfig.get_public_storage_config(),
            'staticfiles': StorageConfig.get_static_storage_config(),
        }
    
    @staticmethod
    def get_static_url():
        """Static files are served by the app under /static/ (WhiteNoise)."""
        return "/static/"
