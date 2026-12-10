import errno
import hashlib
import json
import logging
import os
import shutil
import tempfile
import zipfile
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from celery import shared_task
from django.apps import apps
from django.conf import settings
from django.core.files.base import File
from django.core.management import call_command
from django.db import connections, models
from django.utils import timezone

from superapp.apps.backups.models.backup import Backup
from superapp.apps.backups.storage import is_backup_storage_configured
from superapp.apps.backups.tenancy import MULTI_TENANT_ENABLED, set_current_tenant, unset_current_tenant

logger = logging.getLogger(__name__)

# All backup temp dirs live under one root, so leftovers from killed workers (an OOM SIGKILL skips any
# finally-based cleanup) can be purged by the next run.
BACKUP_TEMP_DIR_PREFIX = "django_backups"
DEFAULT_TEMP_DIR_MAX_AGE_SECONDS = 6 * 60 * 60

# Disk-full errors are not retried: a retry writes the same temp files again and makes it worse.
NO_RETRY_ERRNOS = (errno.ENOSPC, errno.EDQUOT)


def get_backups_setting(name, default):
    """
    Read an optional top-level key of settings.BACKUPS.
    """
    return getattr(settings, "BACKUPS", {}).get(name, default)


def filter_same_tenant(queryset, tenant_id):
    """
    Limit a Backup queryset to one tenant (None: backups without a tenant) when multi-tenancy is enabled.
    """
    if MULTI_TENANT_ENABLED:
        return queryset.filter(tenant_id=tenant_id)
    return queryset


def make_backup_temp_dir():
    """
    Create a temp dir for one backup run under a dedicated root, purging stale sibling dirs first.

    A worker killed mid-backup never runs its cleanup, so every new run sweeps up what previous runs left
    behind. Dirs older than BACKUPS["TEMP_DIR_MAX_AGE_SECONDS"] (default 6 hours) count as stale; set it
    higher than your longest backup run.
    """
    root = Path(tempfile.gettempdir()) / BACKUP_TEMP_DIR_PREFIX
    root.mkdir(parents=True, exist_ok=True)

    max_age = get_backups_setting("TEMP_DIR_MAX_AGE_SECONDS", DEFAULT_TEMP_DIR_MAX_AGE_SECONDS)
    cutoff = timezone.now().timestamp() - max_age
    for entry in root.iterdir():
        try:
            if entry.is_dir() and entry.stat().st_mtime < cutoff:
                shutil.rmtree(entry, ignore_errors=True)
                logger.info(f"Purged stale backup temp dir: {entry}")
        except OSError:
            continue

    return tempfile.mkdtemp(dir=root)


def iter_fixture_objects(json_file_path, chunk_size=1 << 20):
    """
    Yield the objects of a JSON fixture file (a top-level array) one at a time, without loading the whole
    file into memory.

    Args:
        json_file_path: Path to the JSON fixture file
        chunk_size: Number of characters read per chunk

    Yields:
        Parsed fixture objects
    """
    decoder = json.JSONDecoder()
    with open(json_file_path) as f:
        buf = ""
        pos = 0
        started = False
        while True:
            # Skip whitespace and separators, refilling the buffer as needed
            while True:
                while pos < len(buf) and buf[pos] in " \t\r\n,":
                    pos += 1
                if pos < len(buf):
                    break
                chunk = f.read(chunk_size)
                if not chunk:
                    return
                buf = chunk
                pos = 0
            if not started:
                if buf[pos] != "[":
                    # Not a fixture list, nothing to yield
                    return
                started = True
                pos += 1
                continue
            if buf[pos] == "]":
                return
            try:
                obj, end = decoder.raw_decode(buf, pos)
            except json.JSONDecodeError:
                # The object continues in the next chunk
                chunk = f.read(chunk_size)
                if not chunk:
                    raise
                buf = buf[pos:] + chunk
                pos = 0
                continue
            yield obj
            # Advance in place: slicing the buffer after every object would copy up to a chunk per object
            pos = end


def filter_fixture_file(json_file_path, excluded_fields):
    """
    Rewrite a fixture file in place with the excluded fields removed, one object at a time to keep memory
    usage flat.

    Args:
        json_file_path: Path to the JSON fixture file
        excluded_fields: Dict mapping model names to lists of excluded field names
    """
    if not excluded_fields:
        return

    filtered_path = f"{json_file_path}.filtered"
    with open(filtered_path, "w") as out:
        out.write("[\n")
        first = True
        for obj in iter_fixture_objects(json_file_path):
            if isinstance(obj, dict) and "fields" in obj and obj.get("model") in excluded_fields:
                excluded_field_names = excluded_fields[obj["model"]]
                obj["fields"] = {
                    field_name: field_value
                    for field_name, field_value in obj["fields"].items()
                    if field_name not in excluded_field_names
                }
            if not first:
                out.write(",\n")
            json.dump(obj, out, indent=2)
            first = False
        out.write("\n]\n")
    os.replace(filtered_path, json_file_path)


def _get_field_storage(field):
    """
    Get the storage instance for a FileField/ImageField.
    Handles callable storage (e.g. get_public_storage) and direct instances.

    Args:
        field: A Django FileField or ImageField

    Returns:
        The resolved storage instance for the field
    """
    storage = field.storage
    if callable(storage) and not isinstance(storage, type):
        storage = storage()
    return storage


def extract_media_files_from_fixture(fixture_data):
    """
    Extract media file paths from fixture data by examining FileField and ImageField values.
    Returns each file's path along with its storage backend so the correct storage is used
    for reading/writing.

    Args:
        fixture_data: Parsed JSON fixture data

    Returns:
        List of dicts with 'path' and 'storage' keys for each media file referenced in the fixture
    """
    media_files = []
    seen_paths = set()

    if isinstance(fixture_data, dict | str):
        return media_files

    for obj in fixture_data:
        if not isinstance(obj, dict) or 'model' not in obj or 'fields' not in obj:
            continue

        model_name = obj['model']
        fields = obj['fields']

        try:
            # Get the actual model class
            app_label, model_class_name = model_name.split('.')
            model_class = apps.get_model(app_label, model_class_name)

            # Check each field in the fixture
            for field_name, field_value in fields.items():
                if not field_value:
                    continue

                try:
                    # Get the field from the model
                    field = model_class._meta.get_field(field_name)

                    # Check if it's a FileField or ImageField
                    if isinstance(field, (models.FileField, models.ImageField)):
                        # Extract the file path (remove any URL prefixes)
                        if isinstance(field_value, str) and field_value.strip():
                            # Handle both relative paths and full URLs
                            if field_value.startswith('http'):
                                parsed_url = urlparse(field_value)
                                file_path = parsed_url.path.lstrip('/')
                            else:
                                file_path = field_value.lstrip('/')

                            # Remove media URL prefix if present
                            if hasattr(settings, 'MEDIA_URL') and settings.MEDIA_URL:
                                media_url = settings.MEDIA_URL.strip('/')
                                if file_path.startswith(media_url + '/'):
                                    file_path = file_path[len(media_url) + 1:]

                            if file_path and file_path not in seen_paths:
                                seen_paths.add(file_path)
                                storage = _get_field_storage(field)
                                media_files.append({
                                    'path': file_path,
                                    'storage': storage,
                                })

                except Exception as e:
                    # Field might not exist or be accessible, skip it
                    logger.debug(f"Could not process field {field_name} in {model_name}: {e}")
                    continue

        except Exception as e:
            logger.debug(f"Could not process model {model_name}: {e}")
            continue

    return media_files


def copy_media_files_to_backup(media_files, backup_dir):
    """
    Copy media files to the backup directory, preserving the directory structure.
    Uses each file's own storage backend (public, private, etc.) to read the file.

    Args:
        media_files: List of dicts with 'path' and 'storage' keys
        backup_dir: Directory where media files should be copied

    Returns:
        Dict with 'copied' and 'missing' file lists
    """
    copied_files = []
    missing_files = []

    backup_media_dir = Path(backup_dir) / 'media'
    backup_media_dir.mkdir(parents=True, exist_ok=True)

    for media_file in media_files:
        file_path = media_file['path']
        storage = media_file['storage']
        dest_path = backup_media_dir / file_path

        try:
            # Check if file exists in the field's storage backend
            if storage.exists(file_path):
                # Create destination directory if it doesn't exist
                dest_path.parent.mkdir(parents=True, exist_ok=True)

                # Open the file from the field's storage (works with S3, local, etc.)
                with storage.open(file_path, 'rb') as source_file:
                    # Write to local backup directory
                    with open(dest_path, 'wb') as dest_file:
                        # Copy in chunks to handle large files efficiently
                        for chunk in iter(lambda: source_file.read(8192), b''):
                            dest_file.write(chunk)

                copied_files.append(file_path)
                logger.debug(f"Copied media file from storage: {file_path}")

            else:
                missing_files.append(file_path)
                logger.warning(f"Media file not found in storage: {file_path}")

        except Exception as e:
            missing_files.append(file_path)
            logger.error(f"Error copying media file {file_path}: {e}")

    return {
        'copied': copied_files,
        'missing': missing_files
    }


def extract_external_url_fields_from_fixture(fixture_data):
    """
    Extract external URL values from URLField fields that look like media resources
    (images, fonts, etc.). These are URLs stored in fields like thumbnail_url that
    point to external servers and wouldn't be captured by FileField extraction.

    Returns:
        List of dicts with 'url', 'model', 'field', 'pk' keys
    """
    # No audio: the only audio URLs are the stations' live streams (stream_url), which never end. Downloading the
    # first one used the whole time budget (about 21 minutes until 10 MB of a 64 kbit/s stream), so every image
    # after it was skipped.
    MEDIA_EXTENSIONS = {
        '.jpg', '.jpeg', '.png', '.gif', '.webp', '.svg', '.ico', '.bmp', '.tiff',
        '.mp4', '.webm', '.mov', '.avi',
        '.woff', '.woff2', '.ttf', '.otf', '.eot',
        '.pdf',
    }
    external_urls = []
    seen_urls = set()

    if isinstance(fixture_data, dict | str):
        return external_urls

    for obj in fixture_data:
        if not isinstance(obj, dict) or 'model' not in obj or 'fields' not in obj:
            continue

        model_name = obj['model']
        fields = obj['fields']
        pk = obj.get('pk')

        try:
            app_label, model_class_name = model_name.split('.')
            model_class = apps.get_model(app_label, model_class_name)

            for field_name, field_value in fields.items():
                if not field_value or not isinstance(field_value, str):
                    continue

                try:
                    field = model_class._meta.get_field(field_name)
                    if not isinstance(field, models.URLField):
                        continue

                    url = field_value.strip()
                    if not url.startswith('http'):
                        continue

                    parsed = urlparse(url)
                    ext = os.path.splitext(parsed.path)[1].lower()
                    if ext not in MEDIA_EXTENSIONS:
                        continue

                    if url not in seen_urls:
                        seen_urls.add(url)
                        external_urls.append({
                            'url': url,
                            'model': model_name,
                            'field': field_name,
                            'pk': pk,
                        })
                except Exception:
                    continue
        except Exception:
            continue

    return external_urls


def download_external_urls_to_backup(external_urls, backup_dir, timeout=10, max_file_size=10 * 1024 * 1024, total_timeout=300):
    """
    Download external URL resources and save them in the backup directory.
    Files are stored under media/external_urls/ with a deterministic filename
    derived from the URL hash, preserving the original extension.

    Also creates an external_urls_manifest.json mapping URLs to local filenames.

    Args:
        external_urls: List of dicts with 'url', 'model', 'field', 'pk' keys
        backup_dir: Directory where files should be saved
        timeout: Per-URL socket timeout in seconds
        max_file_size: Maximum file size per download (default 10MB)
        total_timeout: Maximum total time for all downloads (default 5 minutes)

    Returns:
        Dict with 'downloaded', 'failed', and 'manifest' keys
    """
    import time

    downloaded = []
    failed = []
    manifest = {}

    if not external_urls:
        return {'downloaded': downloaded, 'failed': failed, 'manifest': manifest}

    ext_dir = Path(backup_dir) / 'media' / 'external_urls'
    ext_dir.mkdir(parents=True, exist_ok=True)
    total = len(external_urls)
    start_time = time.monotonic()

    for i, entry in enumerate(external_urls):
        url = entry['url']

        # Check total timeout
        elapsed = time.monotonic() - start_time
        if elapsed > total_timeout:
            remaining = total - i
            logger.warning(f"External URL download total timeout reached ({total_timeout}s). "
                          f"Skipping remaining {remaining} URLs.")
            for remaining_entry in external_urls[i:]:
                failed.append(remaining_entry['url'])
            break

        try:
            parsed = urlparse(url)
            ext = os.path.splitext(parsed.path)[1].lower() or '.bin'
            url_hash = hashlib.sha256(url.encode()).hexdigest()[:16]
            filename = f"{url_hash}{ext}"
            dest_path = ext_dir / filename

            if dest_path.exists():
                downloaded.append(url)
                manifest[url] = filename
                continue

            req = Request(url, headers={'User-Agent': 'RadioCrestin-Backup/1.0'})
            with urlopen(req, timeout=timeout) as response:
                with open(dest_path, 'wb') as f:
                    bytes_read = 0
                    while True:
                        chunk = response.read(8192)
                        if not chunk:
                            break
                        bytes_read += len(chunk)
                        if bytes_read > max_file_size:
                            logger.warning(f"Skipping {url}: exceeded max file size ({max_file_size} bytes)")
                            break
                        f.write(chunk)

                if bytes_read > max_file_size:
                    dest_path.unlink(missing_ok=True)
                    failed.append(url)
                    continue

            downloaded.append(url)
            manifest[url] = filename

            if (i + 1) % 10 == 0:
                logger.info(f"External URL download progress: {i + 1}/{total}")

        except Exception as e:
            failed.append(url)
            logger.warning(f"Failed to download external URL {url}: {e}")
            # Clean up partial file
            if dest_path.exists():
                dest_path.unlink(missing_ok=True)

    # Write manifest so restore knows which URL maps to which file
    manifest_path = Path(backup_dir) / 'media' / 'external_urls_manifest.json'
    with open(manifest_path, 'w') as f:
        json.dump(manifest, f, indent=2)

    elapsed = time.monotonic() - start_time
    logger.info(f"External URL downloads finished in {elapsed:.1f}s: "
               f"{len(downloaded)} downloaded, {len(failed)} failed out of {total}")

    return {'downloaded': downloaded, 'failed': failed, 'manifest': manifest}


def create_backup_archive(json_file_path, backup_dir, archive_name):
    """
    Create a zip archive containing the JSON backup and media files.

    Args:
        json_file_path: Path to the JSON fixture file
        backup_dir: Directory containing media files
        archive_name: Name for the zip archive

    Returns:
        Path to the created zip archive
    """
    archive_path = Path(backup_dir) / f"{archive_name}.zip"

    with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as zipf:
        # Add the JSON file to the root of the archive with standardized name
        zipf.write(json_file_path, "backup.json")

        # Add all media files in a "media" folder within the archive
        media_dir = Path(backup_dir) / "media"
        if media_dir.exists():
            for file_path in media_dir.rglob("*"):
                if file_path.is_file():
                    # Calculate relative path from media directory
                    relative_path = file_path.relative_to(media_dir)
                    # Ensure all media files are placed inside "media/" folder in the archive
                    archive_media_path = f"media/{relative_path}"
                    zipf.write(file_path, archive_media_path)
                    logger.debug(f"Added to archive: {archive_media_path}")

        # Add a manifest file with backup information
        manifest = {
            "backup_type": "data_with_media",
            "created_at": timezone.now().isoformat(),
            "json_file": "backup.json",
            "media_directory": "media/",
            "format_version": "1.0",
        }

        manifest_json = json.dumps(manifest, indent=2)
        zipf.writestr("backup_manifest.json", manifest_json)

    return archive_path


def get_models_for_backup_type(backup_type):
    """
    Get the list of models to backup based on the backup type.

    Args:
        backup_type: The backup type string

    Returns:
        List of model names to backup, or '*' for all models
    """
    # Get backup types from settings
    backup_types = getattr(settings, "BACKUPS", {}).get("BACKUP_TYPES", {})

    # If the backup type doesn't exist in settings, default to all models
    if backup_type not in backup_types:
        return "*"

    # Get the models from the backup type configuration
    backup_type_config = backup_types.get(backup_type, {})
    return backup_type_config.get("models", "*")


def get_exclude_models_for_backup_type(backup_type):
    """
    Models (app_label.model_name) left out of the dump and of the restore for a backup type.
    """
    return get_backups_setting("BACKUP_TYPES", {}).get(backup_type, {}).get("exclude_models_from_import", [])


def get_dumpdata_options(backup_type, output_path):
    """
    dumpdata / tenant_dumpdata options for a backup type.

    Natural keys make the fixture independent of auto-increment ids of rows that are recreated by migrate
    (content types, permissions), so it loads into a database where those ids differ.
    """
    return {
        "output": output_path,
        "format": "json",
        "indent": 2,
        # The direct connection when there is one: dumpdata uses server-side cursors, which PgBouncer's
        # transaction pooling breaks (settings.DATABASES["direct"]).
        "database": "direct" if "direct" in connections.databases else "default",
        "exclude": get_exclude_models_for_backup_type(backup_type),
        "natural_foreign": True,
        "natural_primary": True,
    }


def get_excluded_fields_for_backup_type(backup_type):
    """
    Get the excluded fields configuration for a backup type.

    Args:
        backup_type: The backup type string

    Returns:
        Dict mapping model names to lists of excluded field names
    """
    # Get backup types from settings
    backup_types = getattr(settings, "BACKUPS", {}).get("BACKUP_TYPES", {})

    # If the backup type doesn't exist in settings, return empty dict
    if backup_type not in backup_types:
        return {}

    # Get the exclude_fields from the backup type configuration
    backup_type_config = backup_types.get(backup_type, {})
    return backup_type_config.get("exclude_fields", {})


@shared_task(
    bind=True,
    name="backups.process_backup",
    max_retries=3,
    default_retry_delay=60,
    queue="priority",
)
def process_backup(self, backup_pk):
    """
    Celery task to create a backup for a tenant.

    Args:
        backup_pk: The primary key of the Backup object to be processed

    Returns:
        The ID of the created backup
    """
    # Clear any existing tenant first
    unset_current_tenant()

    try:
        try:
            backup = Backup.objects.get(pk=backup_pk)
        except Backup.DoesNotExist:
            logger.warning(f"Backup {backup_pk} no longer exists, skipping")
            return None

        # Queued deliveries are checked for duplicates and stale rows. Direct or eager runs (the admin's
        # Retry Backup action uses apply()) always process.
        queued = not (self.request.called_directly or self.request.is_eager)
        if queued and backup.done:
            logger.info(f"Backup {backup_pk} is already done, skipping duplicate delivery")
            return backup.id

        # A newer completed backup of the same type and tenant means this queued row is a leftover from an
        # outage backlog: dumping the same data again only costs memory and disk, so drop the row.
        if queued:
            newer_done = Backup.objects.filter(type=backup.type, done=True, created_at__gt=backup.created_at)
            if filter_same_tenant(newer_done, getattr(backup, "tenant_id", None)).exists():
                logger.warning(f"Dropping stale backup {backup_pk}: a newer {backup.type} backup already completed")
                backup.delete()
                return None

        tenant = getattr(backup, "tenant", None) if MULTI_TENANT_ENABLED else None
        logger.info(f"Processing backup with ID: {backup_pk} for tenant: {tenant} of type: {backup.type}")

        # Set the tenant context
        if MULTI_TENANT_ENABLED and tenant:
            set_current_tenant(tenant)

        backup.started_at = timezone.now()
        backup.save(update_fields=["started_at"])

        # Get models to backup based on backup type
        models_to_backup = get_models_for_backup_type(backup.type)

        # If models_to_backup is '*', backup all models
        if models_to_backup == "*":
            # Get all installed models
            args = []
            for app_config in apps.get_app_configs():
                for model in app_config.get_models():
                    model_name = f"{model._meta.app_label}.{model._meta.model_name}"
                    args.append(model_name)
        else:
            # Use the specific models defined in the backup type
            args = models_to_backup

        logger.info(f"Backing up models: {args}")

        # A dedicated temp dir, removed in finally (and purged by a later run if this worker gets killed)
        temp_dir = make_backup_temp_dir()
        try:
            temp_file_path = os.path.join(temp_dir, "backup.json")

            options = get_dumpdata_options(backup.type, temp_file_path)

            # If multi-tenant is enabled and we have a tenant, use tenant-specific commands
            if MULTI_TENANT_ENABLED and tenant:
                options["tenant_pk"] = tenant.pk
                call_command("tenant_dumpdata", *args, **options)
            else:
                call_command("dumpdata", *args, **options)

            # Remove excluded fields, streaming the file (a large fixture loaded with json.load takes
            # several times its size in memory)
            excluded_fields = get_excluded_fields_for_backup_type(backup.type)
            if excluded_fields:
                logger.info(f"Applying field exclusions: {excluded_fields}")
                filter_fixture_file(temp_file_path, excluded_fields)

            # Extract media files referenced in the fixture, streaming as well
            media_files = extract_media_files_from_fixture(iter_fixture_objects(temp_file_path))
            logger.info(f"Found {len(media_files)} media files referenced in backup")

            # Copy media files to backup directory
            media_copy_result = copy_media_files_to_backup(media_files, temp_dir)

            # Download external URL resources (thumbnail_url, etc.), streaming the fixture again
            external_urls = extract_external_url_fields_from_fixture(iter_fixture_objects(temp_file_path))
            logger.info(f"Found {len(external_urls)} external URL resources to download")
            if external_urls:
                ext_result = download_external_urls_to_backup(external_urls, temp_dir)
                logger.info(
                    f"Downloaded {len(ext_result['downloaded'])} external URLs, {len(ext_result['failed'])} failed"
                )
            logger.info(
                f"Copied {len(media_copy_result['copied'])} media files, "
                f"{len(media_copy_result['missing'])} files were missing"
            )

            # Create backup filename
            backup.finished_at = timezone.now()
            if MULTI_TENANT_ENABLED and tenant:
                archive_name = f'backup_{tenant.pk}_{backup.type}_{backup.finished_at.strftime("%Y%m%d_%H%M%S")}'
            else:
                archive_name = f'backup_{backup.type}_{backup.finished_at.strftime("%Y%m%d_%H%M%S")}'

            # Create zip archive with JSON data and media files
            archive_path = create_backup_archive(temp_file_path, temp_dir, archive_name)

            # Save the zip archive as the backup file
            with open(archive_path, "rb") as archive_file:
                backup.file.save(name=f"{archive_name}.zip", content=File(archive_file), save=True)

            backup.done = True
            backup.save(update_fields=["file", "done", "finished_at"])

            # Log backup statistics
            logger.info(f"Backup completed: {archive_name}.zip")
            logger.info(
                f"Media files: {len(media_copy_result['copied'])} copied, "
                f"{len(media_copy_result['missing'])} missing"
            )
            if media_copy_result["missing"]:
                logger.warning(f"Missing media files: {media_copy_result['missing']}")

            # Cleanup old backups after successful backup creation
            try:
                deleted_count = cleanup_old_backups_for_type(backup.type)
                if deleted_count > 0:
                    logger.info(f"Cleaned up {deleted_count} old backups of type {backup.type}")
            except Exception as e:
                logger.warning(f"Failed to cleanup old backups: {e}")

            return backup.id
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
            logger.debug(f"Cleaned up temp directory: {temp_dir}")
    except Exception as exc:
        if isinstance(exc, OSError) and exc.errno in NO_RETRY_ERRNOS:
            logger.error(f"Backup {backup_pk} failed, disk full (not retrying): {exc}")
            raise
        self.retry(exc=exc)
        return None
    finally:
        unset_current_tenant()


@shared_task(name="backups.automated_backup")
def automated_backup(backup_type="essential_data"):
    """
    Scheduled backup task for any backup type: creates a Backup record, whose post_save signal dispatches
    process_backup.

    It used to wait for process_backup with .get(), which Celery forbids inside a task (RuntimeError), and
    every retry then created another empty Backup row.

    Args:
        backup_type: The type of backup to create

    Returns:
        The ID of the created backup, or None when skipped
    """
    logger.info(f"Starting automated backup of type: {backup_type}")

    # Without a bucket every run would leave another backup that never finishes.
    if not is_backup_storage_configured():
        logger.warning(f"Skipping automated {backup_type} backup: the backup storage is not configured")
        return None

    # Skip while a backup of this type is still pending or running: parallel dumps of the same data
    # multiply memory usage. Only recent rows count, so a crashed run (done stays False) cannot block the
    # schedule forever.
    max_age = get_backups_setting("PENDING_BACKUP_MAX_AGE_SECONDS", 60 * 60)
    pending = Backup.objects.filter(
        type=backup_type,
        done=False,
        created_at__gte=timezone.now() - timedelta(seconds=max_age),
    )
    if filter_same_tenant(pending, None).exists():
        logger.warning(f"Skipping automated {backup_type} backup: a previous backup is still pending")
        return None

    # Get backup type configuration
    backup_types = getattr(settings, "BACKUPS", {}).get("BACKUP_TYPES", {})
    backup_config = backup_types.get(backup_type, {})
    backup_name = backup_config.get("name", backup_type.replace("_", " ").title())

    backup = Backup.objects.create(
        name=f"Scheduled {backup_name} Backup {timezone.now().strftime('%Y-%m-%d')}",
        type=backup_type,
    )
    logger.info(f"Created backup ID: {backup.pk} (type: {backup_type}); processing dispatched via post_save")

    return backup.pk


def cleanup_old_backups_for_type(backup_type):
    """
    Cleanup old backups to maintain retention limit for a specific backup type.

    Args:
        backup_type: The type of backups to cleanup

    Returns:
        Number of backups deleted
    """
    try:
        # Per type: BACKUP_TYPES[<type>]["schedule"]["max_backups"], falling back to RETENTION.MAX_BACKUPS
        backup_config = get_backups_setting("BACKUP_TYPES", {}).get(backup_type, {})
        max_backups = (backup_config.get("schedule") or {}).get("max_backups") or get_backups_setting(
            "RETENTION", {}
        ).get("MAX_BACKUPS", 30)

        logger.info(f"Cleaning up old backups for type: {backup_type}, keeping {max_backups} most recent")

        # Get all completed backups of the specified type, ordered by creation date (newest first)
        completed_backups = Backup.objects.filter(type=backup_type, done=True).order_by("-created_at")

        # Count total backups
        total_backups = completed_backups.count()

        if total_backups > max_backups:
            # Get backups to delete (everything beyond the retention limit)
            backups_to_delete = completed_backups[max_backups:]
            delete_count = backups_to_delete.count()

            logger.info(f"Found {total_backups} backups, will delete {delete_count} old backups")

            # Delete old backup files and records
            for backup in backups_to_delete:
                if backup.file:
                    try:
                        backup.file.delete(save=False)
                        logger.info(f"Deleted backup file: {backup.file.name}")
                    except Exception as e:
                        logger.warning(f"Could not delete backup file {backup.file.name}: {e}")

                backup.delete()
                logger.info(f"Deleted backup record: {backup.name}")

            logger.info(f"Cleanup completed. Deleted {delete_count} old backups")
            return delete_count
        else:
            logger.info(f"No cleanup needed. Found {total_backups} backups, limit is {max_backups}")
            return 0

    except Exception as exc:
        logger.error(f"Error in backup cleanup: {exc}")
        raise


def create_backup_synchronously(backup_type, target_file_path=None, tenant=None):
    """
    Create a backup synchronously without using Celery.

    Args:
        backup_type: The backup type from BACKUPS.BACKUP_TYPES settings
        target_file_path: Optional path where to save the backup file
        tenant: Optional tenant object for multi-tenant setups

    Returns:
        Dict with backup info: {'backup_id': int, 'file_path': str, 'archive_path': str}
    """
    # Clear any existing tenant first
    unset_current_tenant()

    try:
        if tenant and MULTI_TENANT_ENABLED:
            set_current_tenant(tenant)

        # Generate backup name
        timestamp = timezone.now().strftime("%Y%m%d_%H%M%S")
        if tenant and MULTI_TENANT_ENABLED:
            backup_name = f"Synchronous Backup - Tenant {tenant.pk} - {backup_type} - {timestamp}"
        else:
            backup_name = f"Synchronous Backup - {backup_type} - {timestamp}"

        logger.info(f"Creating synchronous backup: {backup_name}")

        # Create backup record; this function processes it inline, so suppress the post_save dispatch
        backup = Backup(name=backup_name, type=backup_type)
        backup._skip_async_processing = True
        backup.save()

        backup.started_at = timezone.now()
        backup.save(update_fields=["started_at"])

        # Get models to backup based on backup type
        models_to_backup = get_models_for_backup_type(backup_type)

        # If models_to_backup is '*', backup all models
        if models_to_backup == "*":
            args = []
            for app_config in apps.get_app_configs():
                for model in app_config.get_models():
                    model_name = f"{model._meta.app_label}.{model._meta.model_name}"
                    args.append(model_name)
        else:
            args = models_to_backup

        logger.info(f"Backing up models: {args}")

        # A dedicated temp dir, removed in finally (and purged by a later run if this process gets killed)
        temp_dir = make_backup_temp_dir()
        try:
            temp_file_path = os.path.join(temp_dir, "backup.json")

            options = get_dumpdata_options(backup_type, temp_file_path)

            # If multi-tenant is enabled and we have a tenant, use tenant-specific commands
            if MULTI_TENANT_ENABLED and tenant:
                options["tenant_pk"] = tenant.pk
                call_command("tenant_dumpdata", *args, **options)
            else:
                call_command("dumpdata", *args, **options)

            # Remove excluded fields, streaming the file (a large fixture loaded with json.load takes
            # several times its size in memory)
            excluded_fields = get_excluded_fields_for_backup_type(backup_type)
            if excluded_fields:
                logger.info(f"Applying field exclusions: {excluded_fields}")
                filter_fixture_file(temp_file_path, excluded_fields)

            # Extract media files referenced in the fixture, streaming as well
            media_files = extract_media_files_from_fixture(iter_fixture_objects(temp_file_path))
            logger.info(f"Found {len(media_files)} media files referenced in backup")

            # Copy media files to backup directory
            media_copy_result = copy_media_files_to_backup(media_files, temp_dir)

            # Download external URL resources (thumbnail_url, etc.), streaming the fixture again
            external_urls = extract_external_url_fields_from_fixture(iter_fixture_objects(temp_file_path))
            logger.info(f"Found {len(external_urls)} external URL resources to download")
            if external_urls:
                ext_result = download_external_urls_to_backup(external_urls, temp_dir)
                logger.info(
                    f"Downloaded {len(ext_result['downloaded'])} external URLs, {len(ext_result['failed'])} failed"
                )
            logger.info(
                f"Copied {len(media_copy_result['copied'])} media files, "
                f"{len(media_copy_result['missing'])} files were missing"
            )

            # Create backup filename
            backup.finished_at = timezone.now()
            if MULTI_TENANT_ENABLED and tenant:
                archive_name = f'backup_{tenant.pk}_{backup.type}_{backup.finished_at.strftime("%Y%m%d_%H%M%S")}'
            else:
                archive_name = f'backup_{backup.type}_{backup.finished_at.strftime("%Y%m%d_%H%M%S")}'

            # Create zip archive with JSON data and media files
            archive_path = create_backup_archive(temp_file_path, temp_dir, archive_name)

            # Save to target file path if specified
            final_file_path = None
            if target_file_path:
                # Create target directory if it doesn't exist
                target_path = Path(target_file_path)
                target_dir = target_path.parent
                if not target_dir.exists():
                    target_dir.mkdir(parents=True, exist_ok=True)
                    logger.info(f"Created directory: {target_dir}")

                shutil.copy2(archive_path, target_file_path)
                final_file_path = target_file_path

            # Save the zip archive as the backup file for record keeping
            with open(archive_path, "rb") as archive_file:
                backup.file.save(name=f"{archive_name}.zip", content=File(archive_file), save=True)

            backup.done = True
            backup.save(update_fields=["file", "done", "finished_at"])

            # Log backup statistics
            logger.info(f"Backup completed: {archive_name}.zip")
            logger.info(
                f"Media files: {len(media_copy_result['copied'])} copied, "
                f"{len(media_copy_result['missing'])} missing"
            )
            if media_copy_result["missing"]:
                logger.warning(f"Missing media files: {media_copy_result['missing']}")

            # Cleanup old backups after successful backup creation
            try:
                deleted_count = cleanup_old_backups_for_type(backup_type)
                if deleted_count > 0:
                    logger.info(f"Cleaned up {deleted_count} old backups of type {backup_type}")
            except Exception as e:
                logger.warning(f"Failed to cleanup old backups: {e}")

            return {
                "backup_id": backup.id,
                "file_path": final_file_path or backup.file.path,
                "archive_path": str(archive_path),
                "media_stats": media_copy_result,
            }
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
            logger.debug(f"Cleaned up temp directory: {temp_dir}")
    except Exception as exc:
        logger.error(f"Error in synchronous backup creation: {exc}")
        raise
    finally:
        unset_current_tenant()
