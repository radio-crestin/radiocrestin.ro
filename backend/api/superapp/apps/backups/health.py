"""Health checks of the backups app (found by the health app, ``superapp.apps.health``):

- ``backup-storage``: the backup bucket answers. Read-only: one ``exists()`` call (a HEAD request) for a name that is
  never written, with a 1 second connect and read timeout and no retries, so a bucket that doesn't answer fails the
  check instead of hanging it. Like the sync from S3, it needs ``s3:ListBucket`` (S3 answers 403 without it).
- ``last-backup``: every backup type with a schedule has a finished backup, and the newest one is no older than its
  schedule allows (one hour of grace for the backup to run).

Skipped while no backup type has a schedule and no backup storage is configured. Neither names a bucket, a host or an
error text; the log has them.
"""

from __future__ import annotations

import copy
import logging
import threading

from django.conf import settings
from django.utils import timezone
from django.utils.timesince import timesince
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

logger = logging.getLogger(__name__)

try:
    from superapp.apps.health import Finding, check
except ImportError:  # the health app isn't installed: nothing to register
    check = None

PROBE_NAME = "backups/health-probe"  # asked for, never written
TIMEOUT = 1.0  # seconds to connect to the bucket, and for its answer
GRACE_SECONDS = 60 * 60  # how late a scheduled backup may finish before the check warns
SCHEDULE_PREFIX = "backups-scheduled-"


def scheduled_types() -> dict[str, object]:
    """Backup type -> its celery beat schedule, for every type whose schedule is enabled."""
    found = {}
    for name, entry in (getattr(settings, "CELERY_BEAT_SCHEDULE", None) or {}).items():
        if name.startswith(SCHEDULE_PREFIX) and entry.get("task") == "backups.automated_backup":
            backup_type = (entry.get("kwargs") or {}).get("backup_type")
            if backup_type:
                found[backup_type] = entry["schedule"]
    return found


def backup_storage():
    from .models.backup import Backup

    return Backup._meta.get_field("file").storage


_probe_lock = threading.Lock()
_probes: dict[int, object] = {}


def probe_storage(storage):
    """A copy of the backup storage that gives up quickly: short timeouts, no retries (S3 only)."""
    if not hasattr(storage, "client_config"):
        return storage
    with _probe_lock:
        probe = _probes.get(id(storage))
        if probe is None:
            from botocore.config import Config

            probe = copy.copy(storage)  # its own clients: S3 storages reset their connections when copied
            probe.client_config = storage.client_config.merge(
                Config(connect_timeout=TIMEOUT, read_timeout=TIMEOUT, retries={"max_attempts": 1, "mode": "standard"})
            )
            _probes[id(storage)] = probe
        return probe


def storage_finding(storage) -> Finding:
    from .storage import is_backup_storage_configured

    if not is_backup_storage_configured(storage):
        if scheduled_types():
            return Finding.fail(
                _("The backup storage isn't configured: scheduled backups can't run."),
                _("Set S3_BACKUPS (or the project's AWS_* settings) with a bucket name."),
            )
        return Finding.skipped(_("No backup storage is configured and no backup is scheduled."))
    try:
        probe_storage(storage).exists(PROBE_NAME)
    except Exception:  # noqa: BLE001 - any storage backend's errors
        logger.warning("Health check: the backup storage doesn't answer", exc_info=True)
        return Finding.fail(
            _("The backup storage doesn't answer: backups and restores will fail."),
            _("Check S3_BACKUPS (bucket, credentials, s3:ListBucket); the worker log says why."),
        )
    return Finding.ok(_("The backup storage answers."))


def last_backup_finding(now=None) -> Finding:
    from .models.backup import Backup
    from .tasks.backup import filter_same_tenant

    schedules = scheduled_types()
    if not schedules:
        return Finding.skipped(_("No backup is scheduled (BACKUPS, a type's schedule)."))
    now = now or timezone.now()
    types = getattr(settings, "BACKUPS", {}).get("BACKUP_TYPES", {})
    late, newest = [], None
    for backup_type, schedule in schedules.items():
        label = str(types.get(backup_type, {}).get("name", backup_type))
        done = Backup.objects.filter(type=backup_type, done=True, finished_at__isnull=False).order_by("-finished_at")
        last = filter_same_tenant(done, None).only("finished_at").first()  # scheduled backups have no tenant
        if last is None:
            late.append(_("no “%(type)s” backup has finished yet") % {"type": label})
            continue
        newest = last.finished_at if newest is None else max(newest, last.finished_at)
        overdue = -schedule.remaining_estimate(last.finished_at).total_seconds()
        if overdue > GRACE_SECONDS:
            late.append(
                _("the last “%(type)s” backup finished %(ago)s ago")
                % {"type": label, "ago": timesince(last.finished_at, now)}
            )
    if late:
        return Finding.warn(
            _("Scheduled backups are late: %(late)s.") % {"late": "; ".join(late)},
            _("Check that the priority worker runs (make worker-logs) and look at the latest backups."),
        )
    return Finding.ok(_("Scheduled backups are on time (newest %(ago)s ago).") % {"ago": timesince(newest, now)})


if check is not None:

    @check("backup-storage", gettext_lazy("Backup storage"), order=20)
    def backup_storage_check() -> Finding:
        return storage_finding(backup_storage())

    @check("last-backup", gettext_lazy("Scheduled backups"), order=21)
    def last_backup() -> Finding:
        return last_backup_finding()
