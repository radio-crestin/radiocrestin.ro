"""
Backup scheduling utilities for Celery Beat configuration.
"""

import logging

from django.db import DEFAULT_DB_ALIAS
from django.db.models.signals import post_migrate

logger = logging.getLogger(__name__)


def setup_backup_schedules(main_settings):
    """
    Configure Celery Beat schedules for backup tasks based on backup type configurations.
    Automatically removes schedules that are no longer enabled or defined.
    Also manages PeriodicTask records in the database, disabling tasks that are not enabled.

    Args:
        main_settings: Django settings dictionary to update
    """
    # Initialize CELERY_BEAT_SCHEDULE if it doesn't exist
    if "CELERY_BEAT_SCHEDULE" not in main_settings:
        main_settings["CELERY_BEAT_SCHEDULE"] = {}

    # First, remove all existing backup schedules to clean up disabled/removed ones
    tasks_to_remove = [
        task_name
        for task_name in main_settings["CELERY_BEAT_SCHEDULE"].keys()
        if task_name.startswith("backups-scheduled-")
    ]

    for task_name in tasks_to_remove:
        del main_settings["CELERY_BEAT_SCHEDULE"][task_name]
        logger.debug(f"Removed existing scheduled backup task: {task_name}")

    if tasks_to_remove:
        logger.info(f"Cleaned up {len(tasks_to_remove)} existing backup scheduled tasks")

    # PeriodicTask rows are enabled/disabled after migrate and when beat starts (see connect_periodic_task_sync)

    try:
        from celery.schedules import crontab
    except ImportError:
        logger.warning("Celery not installed, skipping backup schedule setup")
        return

    # Add enabled backup tasks based on backup type schedules
    backup_types = main_settings.get("BACKUPS", {}).get("BACKUP_TYPES", {})
    # A tick not consumed in time is stale: the next tick supersedes it. Without an expiry, the ticks queued
    # during an outage (broker up, database or workers down) all run at once on recovery.
    tick_expires = main_settings.get("BACKUPS", {}).get("SCHEDULE_TASK_EXPIRES_SECONDS", 30 * 60)
    enabled_count = 0

    for backup_type, config in backup_types.items():
        schedule_config = config.get("schedule")
        if schedule_config and schedule_config.get("enabled", False):
            task_name = f"backups-scheduled-{backup_type}-backup"

            # Create crontab schedule from configuration
            schedule_kwargs = {}
            if "hour" in schedule_config:
                schedule_kwargs["hour"] = schedule_config["hour"]
            if "minute" in schedule_config:
                schedule_kwargs["minute"] = schedule_config["minute"]
            if "day_of_week" in schedule_config:
                schedule_kwargs["day_of_week"] = schedule_config["day_of_week"]
            if "day_of_month" in schedule_config:
                schedule_kwargs["day_of_month"] = schedule_config["day_of_month"]

            main_settings["CELERY_BEAT_SCHEDULE"][task_name] = {
                "task": "backups.automated_backup",
                "schedule": crontab(**schedule_kwargs),
                "kwargs": {"backup_type": backup_type},
                "options": {"expires": tick_expires},
            }

            enabled_count += 1
            logger.info(f"Configured scheduled backup for {backup_type}: {schedule_kwargs}")

    logger.info(f"Backup schedule setup complete: {enabled_count} scheduled backups enabled")


def sync_periodic_tasks_after_migrate(sender, using=DEFAULT_DB_ALIAS, **kwargs):
    manage_periodic_tasks(using=using)


def sync_periodic_tasks_on_beat_start(sender=None, **kwargs):
    manage_periodic_tasks()


def connect_periodic_task_sync(app_config):
    """
    Run manage_periodic_tasks() after `migrate` and when Celery beat starts (both synchronous contexts).

    beat_init fires after the DatabaseScheduler has written CELERY_BEAT_SCHEDULE to the database, so a backup
    schedule that was removed from the settings is disabled before beat runs it.
    """
    post_migrate.connect(
        sync_periodic_tasks_after_migrate, sender=app_config, dispatch_uid="backups.sync_periodic_tasks_after_migrate"
    )
    try:
        from celery.signals import beat_init
    except ImportError:
        return
    beat_init.connect(sync_periodic_tasks_on_beat_start, dispatch_uid="backups.sync_periodic_tasks_on_beat_start")


def manage_periodic_tasks(using=DEFAULT_DB_ALIAS):
    """
    Manage PeriodicTask records in the database, disabling backup tasks that are not enabled.
    Runs after migrate and when beat starts (connect_periodic_task_sync), never at import or in ready().
    """
    try:
        from django.conf import settings
        from django.db import connections
        from django_celery_beat.models import PeriodicTask
    except ImportError:
        logger.debug("django_celery_beat not installed, skipping PeriodicTask management")
        return

    try:
        # Check if the database table exists before querying
        table_names = connections[using].introspection.table_names()
        if "django_celery_beat_periodictask" not in table_names:
            logger.debug("django_celery_beat_periodictask table not found, skipping PeriodicTask management")
            return

        # Get all backup-related periodic tasks from database
        backup_tasks = PeriodicTask.objects.using(using).filter(name__startswith="backups-scheduled-")

        if not backup_tasks.exists():
            logger.debug("No backup PeriodicTasks found in database")
            return

        # Get currently enabled backup types
        backup_types = getattr(settings, "BACKUPS", {}).get("BACKUP_TYPES", {})
        enabled_tasks = set()

        for backup_type, config in backup_types.items():
            schedule_config = config.get("schedule")
            if schedule_config and schedule_config.get("enabled", False):
                task_name = f"backups-scheduled-{backup_type}-backup"
                enabled_tasks.add(task_name)

        # Process each backup task in database
        disabled_count = 0
        enabled_count = 0

        for task in backup_tasks:
            if task.name in enabled_tasks:
                # Task should be enabled
                if not task.enabled:
                    task.enabled = True
                    task.save(update_fields=["enabled"])
                    enabled_count += 1
                    logger.info(f"Enabled PeriodicTask: {task.name}")
            else:
                # Task should be disabled
                if task.enabled:
                    task.enabled = False
                    task.save(update_fields=["enabled"])
                    disabled_count += 1
                    logger.info(f"Disabled PeriodicTask: {task.name}")

        if disabled_count > 0 or enabled_count > 0:
            logger.info(f"PeriodicTask management complete: {enabled_count} enabled, {disabled_count} disabled")

    except Exception as e:
        logger.warning(f"Error managing PeriodicTask records: {e}")
