from django.conf import settings
from django.core.management.base import BaseCommand
from django_celery_results.models import TaskResult

from superapp.apps.tasks.celery_entrypoint import celery_app

# The queue of the priority worker (the default project's scripts/run-priority-worker.sh runs `-Q priority`).
# It is not one of the app's configured queues, so it is named here to be purged as well.
PRIORITY_QUEUE = "priority"


def get_task_queues():
    """Names of the queues to purge: the app's configured queues (the default `celery` queue and any
    `CELERY_TASK_QUEUES`) and the priority worker's queue."""
    return sorted(set(celery_app.amqp.queues) | {PRIORITY_QUEUE})


def drop_all_tasks(queues=None):
    """Purge the pending messages of the broker queues and delete the stored task results.

    Only the queues are purged, on any broker Celery supports, so the cache and anything else stored next to the
    broker stay (up to v0.0.9 this ran FLUSHALL on Redis). Returns the number of purged messages.
    """
    if not settings.CELERY_BROKER_URL:
        raise ValueError("No Celery broker configured: set CELERY_BROKER_URL or REDIS_BROKER_URL")

    purged = 0
    with celery_app.connection_for_write() as connection:
        for queue in queues or get_task_queues():
            # A fresh channel per queue: purging a queue the broker does not have (yet)
            # is a channel error that closes the channel on RabbitMQ.
            try:
                with connection.channel() as channel:
                    purged += channel.queue_purge(queue) or 0
            except connection.channel_errors:
                pass

    TaskResult.objects.all().delete()
    return purged


class Command(BaseCommand):
    help = "Purge the pending Celery messages from the broker queues and delete the stored task results."

    def add_arguments(self, parser):
        parser.add_argument(
            "--queue",
            action="append",
            dest="queues",
            help="Queue to purge (repeatable). Default: the app's configured queues and the priority queue.",
        )

    def handle(self, *args, **options):
        queues = options["queues"] or get_task_queues()
        purged = drop_all_tasks(queues)
        self.stdout.write(
            self.style.SUCCESS(
                f"Purged {purged} pending message(s) from {', '.join(queues)} and deleted the stored task results."
            )
        )
