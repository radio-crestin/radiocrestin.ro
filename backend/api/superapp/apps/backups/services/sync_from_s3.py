"""
Create Backup records for archives that exist in the backup storage but not in the database, e.g. after
restoring the database from an older dump or when a new environment shares the backup bucket.
"""

import logging
import re
from datetime import datetime

from django.conf import settings
from django.utils import timezone

from superapp.apps.backups.models.backup import Backup
from superapp.apps.backups.storage import PrivateBackupStorage
from superapp.apps.backups.tenancy import MULTI_TENANT_ENABLED, get_tenant_model, unset_current_tenant

logger = logging.getLogger(__name__)

# backup_<type>_<YYYYMMDD_HHMMSS>.zip or backup_<tenant pk>_<type>_<YYYYMMDD_HHMMSS>.zip (written by the tasks)
TASK_ARCHIVE_PATTERN = re.compile(r"backup_(?:(?P<tenant>\d+)_)?(?P<type>\w+?)_(?P<ts>\d{8}_\d{6})\.zip$")
# backup-<YYYYMMDD_HHMMSS>.zip or backup-<type>-<YYYYMMDD_HHMMSS>.zip (typical create_backup --file names)
COMMAND_ARCHIVE_PATTERN = re.compile(r"backup-(?:(?P<type>\w+?)-)?(?P<ts>\d{8}_\d{6})\.zip$")


def parse_backup_filename(filename):
    """
    Parse a backup archive name into its type, timestamp and (multi-tenant archives) tenant pk.

    Returns:
        Dict with 'type', 'finished_at' and 'tenant_id' (None when absent), or None if unparseable.
    """
    name = filename.rsplit("/", 1)[-1]
    for pattern in (TASK_ARCHIVE_PATTERN, COMMAND_ARCHIVE_PATTERN):
        match = pattern.match(name)
        if not match:
            continue
        try:
            finished_at = timezone.make_aware(datetime.strptime(match.group("ts"), "%Y%m%d_%H%M%S"))
        except ValueError:
            continue
        groups = match.groupdict()
        return {
            "type": groups.get("type") or "all_models",
            "finished_at": finished_at,
            "tenant_id": int(groups["tenant"]) if groups.get("tenant") else None,
        }
    return None


def _fallback_backup_type(backup_types):
    if "all_models" in backup_types or not backup_types:
        return "all_models"
    return next(iter(backup_types))


def _existing_tenant_ids(tenant_ids):
    if not MULTI_TENANT_ENABLED or not tenant_ids:
        return set()
    return set(get_tenant_model().objects.filter(pk__in=tenant_ids).values_list("pk", flat=True))


def sync_backups_from_s3():
    """
    List the .zip archives under Backup.file's upload_to prefix in the backup storage and create a done
    Backup record for each one that has no record yet.

    Returns:
        Dict with 'created' and 'skipped' counts.
    """
    storage = PrivateBackupStorage()
    prefix = Backup._meta.get_field("file").upload_to.strip("/")

    try:
        _dirs, files = storage.listdir(prefix)
    except Exception as e:
        logger.error(f"Failed to list backup storage directory '{prefix}': {e}")
        raise

    # See every tenant's records, not only the current one's
    unset_current_tenant()
    existing_files = set(Backup.objects.exclude(file="").values_list("file", flat=True))
    backup_types = getattr(settings, "BACKUPS", {}).get("BACKUP_TYPES", {})

    archives = []
    for filename in sorted(files):
        if not filename.endswith(".zip"):
            continue
        file_path = f"{prefix}/{filename}"
        if file_path in existing_files:
            continue
        archives.append((filename, file_path, parse_backup_filename(filename) or {}))

    known_tenants = _existing_tenant_ids({parsed["tenant_id"] for _, _, parsed in archives if parsed.get("tenant_id")})

    created = 0
    for filename, file_path, parsed in archives:
        backup_type = parsed.get("type")
        if backup_type not in backup_types:
            backup_type = _fallback_backup_type(backup_types)
        finished_at = parsed.get("finished_at")

        backup = Backup(
            name=f"Synced from S3 - {filename}"[:100],
            type=backup_type,
            file=file_path,
            done=True,
            started_at=finished_at,
            finished_at=finished_at,
        )
        if parsed.get("tenant_id") in known_tenants:
            backup.tenant_id = parsed["tenant_id"]
        # The archive already exists: nothing to process
        backup._skip_async_processing = True
        backup.save()
        created += 1
        logger.info(f"Synced backup from S3: {file_path}")

    skipped = sum(1 for f in files if f.endswith(".zip")) - created
    logger.info(f"S3 sync complete: {created} created, {skipped} skipped")
    return {"created": created, "skipped": skipped}
