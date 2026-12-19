import logging

from django.db.models.signals import post_save
from django.dispatch import receiver

from superapp.apps.backups.models.backup import Backup
from superapp.apps.backups.tasks.backup import get_backups_setting, process_backup

logger = logging.getLogger(__name__)


@receiver(post_save, sender=Backup)
def backup_post_save(sender, instance, created, raw, **kwargs):
    """
    Signal handler for Backup model post-save.
    """
    if raw:
        return
    # Callers that process the backup themselves (create_backup_synchronously, the create_backup command)
    # set this attribute so the backup is not processed a second time by a worker.
    if getattr(instance, "_skip_async_processing", False):
        return
    if created:
        logger.info(f"New backup created with ID: {instance.pk}")
        # The expiry keeps a backlog built up during an outage from replaying all at once on recovery
        process_backup.apply_async(
            args=[instance.pk],
            expires=get_backups_setting("PROCESS_TASK_EXPIRES_SECONDS", 60 * 60),
        )
