# Django SuperApp - Tasks
[CHANGELOG.md](CHANGELOG.md) lists the changes of every version and the upgrade steps to do by hand after `copier update`.

### What you get

A "Celery Management" sidebar group with the results of every task and the schedules of celery beat.

![Task results](docs/screenshots/task-results.png)
**Task results**: every task run with its schedule, state and worker; "Drop all tasks" empties the queues and results.

![Scheduled tasks](docs/screenshots/scheduled-tasks.png)
**Scheduled tasks**: celery beat's schedules (crontab, interval, clocked, solar), edited in the admin.

![Failed task](docs/screenshots/failed-task.png)
**Task detail**: arguments, result and traceback of a single run.

### Getting Started
1. Create the project with `django_superapp bootstrap-project` (run `django_superapp docs` to download the latest best practices).
2. Setup `tasks` app using the below instructions:
```bash
cd my_superapp;
cd superapp/apps;
django_superapp bootstrap-app \
    --template-repo https://github.com/django-superapp/django-superapp-tasks ./tasks;
cd ../../;
```
3. No migrations: the app has no models (`superapp.yml`: `migrations: shipped`).

## Settings

The component configures Celery (broker, results in the database, `django_celery_beat`'s database scheduler) in
its `settings.py`; projects don't edit that file.

### Broker

- `CELERY_BROKER_URL` (environment): the broker URL, any broker Celery supports (`redis://...`, `amqp://...`).
- `REDIS_BROKER_URL` (environment): used as the broker when `CELERY_BROKER_URL` is unset or empty, and for the Redis
  cache below.

### Cache

Celery's `django-cache` backend uses the project's default cache.

- If the project's `superapp/settings.py` defines `CACHES`, the component keeps it.
- If it defines none and `REDIS_BROKER_URL` is set, the component configures a Redis cache on that URL.

## Dropping all tasks

`python manage.py truncate_all_tasks` (or "Drop all tasks" on the task results page) purges the pending messages of
the broker queues and deletes the stored task results. It purges the app's configured queues and `priority`; name
other queues with `--queue` (repeatable). Only the queues are purged, so the cache and anything else on the broker's
server stay.

## Docker Compose Configuration

The default-project's `docker-compose.yml` already has both workers, in the `workers` profile, which
`make start-docker` turns on when `superapp/apps/tasks` exists:

- **worker** (`./scripts/run-worker.sh`): regular tasks.
- **priority-worker** (`./scripts/run-priority-worker.sh`): the `priority` queue (backups, for example).

Both depend on `postgres` (healthy) and `redis`, read `.env` and report their health with
`python scripts/healthcheck.py worker`. A project made from an older default-project that lacks them copies the two
services from the default-project's `docker-compose.yml`.

## Adding Tasks to Other Apps

### Minimal Setup
To add tasks to any app in the superapp structure:

1. **Create task file**: Add `tasks.py` or `tasks/` directory in your app
2. **Import decorator**: Use `from celery import shared_task`
3. **Define tasks**: Decorate functions with `@shared_task`

### Example Task
```python
from celery import shared_task
import logging

logger = logging.getLogger(__name__)

@shared_task
def process_data(data_id: int):
    """Process data asynchronously"""
    try:
        # Your processing logic
        result = {"status": "completed", "data_id": data_id}
        logger.info(f"Processed data: {data_id}")
        return result
    except Exception as error:
        logger.error(f"Processing failed: {error}")
        return {"status": "failed", "error": str(error)}

@shared_task(bind=True, max_retries=3)
def retry_task(self, param):
    """Task with retry logic"""
    try:
        # Your logic here
        return {"success": True}
    except Exception as error:
        # Exponential backoff retry
        self.retry(countdown=60 * 2**self.request.retries)
```

### Usage
```python
# Queue task immediately
process_data.delay(123)

# Schedule for later
from datetime import datetime, timedelta
process_data.apply_async(args=[123], eta=datetime.now() + timedelta(minutes=5))
```

### Auto-Discovery
Tasks are automatically discovered by Celery - no additional configuration needed. Just ensure your app is in `INSTALLED_APPS`.
