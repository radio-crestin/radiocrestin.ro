"""``manage.py configure_s3_cors``: let the site's pages read the public S3 bucket's files (fonts, scripts).

Replaces the bucket's CORS rules with one: ``GET`` and ``HEAD`` from ``CSRF_TRUSTED_ORIGINS`` and ``SITE_URL``. Needs
``boto3`` (not in requirements.txt) and ``S3_PUBLIC``, a dict with ``access_key``, ``secret_key``, ``endpoint_url``,
``bucket_name`` and optionally ``signature_version`` (default ``s3v4``). Without an ``access_key`` or any origin it only
warns.
"""

import boto3
from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Configure CORS on S3 public bucket to allow static assets from configured domains"

    def handle(self, *args, **options):
        s3_cfg = getattr(settings, "S3_PUBLIC", {})
        if not s3_cfg.get("access_key"):
            self.stdout.write(self.style.WARNING("S3_PUBLIC not configured, skipping CORS setup"))
            return

        # Build allowed origins from CSRF_TRUSTED_ORIGINS and SITE_URL
        allowed_origins = list(getattr(settings, "CSRF_TRUSTED_ORIGINS", []))
        site_url = getattr(settings, "SITE_URL", "")
        if site_url and site_url not in allowed_origins:
            allowed_origins.append(site_url)

        if not allowed_origins:
            self.stdout.write(self.style.WARNING("No origins configured, skipping CORS setup"))
            return

        client = boto3.client(
            "s3",
            aws_access_key_id=s3_cfg["access_key"],
            aws_secret_access_key=s3_cfg["secret_key"],
            endpoint_url=s3_cfg["endpoint_url"],
            config=boto3.session.Config(signature_version=s3_cfg.get("signature_version", "s3v4")),
        )

        cors_config = {
            "CORSRules": [
                {
                    "AllowedHeaders": ["*"],
                    "AllowedMethods": ["GET", "HEAD"],
                    "AllowedOrigins": allowed_origins,
                    "ExposeHeaders": ["ETag", "Content-Length", "Content-Type"],
                    "MaxAgeSeconds": 86400,
                },
            ]
        }

        bucket_name = s3_cfg["bucket_name"]
        client.put_bucket_cors(Bucket=bucket_name, CORSConfiguration=cors_config)

        self.stdout.write(
            self.style.SUCCESS(f"CORS configured on bucket '{bucket_name}' for origins: {', '.join(allowed_origins)}")
        )
