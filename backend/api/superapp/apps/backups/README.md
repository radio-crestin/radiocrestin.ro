# Django SuperApp - Backups
[CHANGELOG.md](CHANGELOG.md) lists the changes of every version and the upgrade steps to do by hand after `copier update`.

### What you get

![Backups](docs/screenshots/backups.png)
**Backups**: scheduled and manual backups per type, archived in S3; "Sync Backups from S3" adds unknown archives.

![Backup detail](docs/screenshots/backup-detail.png)
**Backup detail**: type, archive download, start and finish time, and "Retry Backup".

![Restore with an error](docs/screenshots/restore-with-error.png)
**Restores**: restore a backup or an uploaded archive; a failed restore keeps its error for "Retry Restore".

### Getting Started
1. Create the project with `django_superapp bootstrap-project` (run `django_superapp docs` to download the latest best practices).
2. Setup `backups` app using the below instructions:
```bash
cd my_superapp;
cd superapp/apps;
django_superapp bootstrap-app \
    --template-repo https://github.com/django-superapp/django-superapp-backups ./backups;
cd ../../;
```
3. Create the migrations in the project: `make makemigrations`, then `make migrate`, and commit
`superapp/apps/backups/migrations/`. The models depend on the project (a tenant field only with multi-tenancy, see
below), so the app ships no migrations: `superapp.yml` says `migrations: project`, and copier never adds, changes
or deletes a file in `migrations/`. Run `make makemigrations` again after every update of the app (`django_superapp
update` reminds you) and after turning multi-tenancy on or off. A `0001_initial.py` that v0.1.2 shipped stays in
your project as your own migration.

4. Configure backups in `superapp/apps/backups/config/__init__.py`. The `config/` folder belongs to the project:
the component doesn't ship it and copier never creates, updates or deletes it, so commit it with the project's code.
Without a configuration the component uses a single unscheduled `all_models` type. (A `BACKUPS` dict in the
project's `superapp/settings.py` still works; keys set in `config/` win.)
```python
# superapp/apps/backups/config/__init__.py
from django.utils.translation import gettext_lazy as _

BACKUPS = {
    # Replaces the default types as a whole
    "BACKUP_TYPES": {
        "all_models": {
            "name": _("All Models"),
            "description": _("Backup all models"),
            "models": "*",
            # Left out of the dump and of the restore
            "exclude_models_from_import": [
                "contenttypes.contenttype",
                "auth.permission",
                "sessions.session",
                "admin.logentry",
            ],
            "schedule": {
                "enabled": True,
                "hour": "*/3",  # crontab fields: minute, hour, day_of_week, day_of_month
                "minute": 0,
                "max_backups": 240,  # completed backups of this type to keep
            },
        },
        "essential_data": {
            "name": _("Essential Data"),
            "description": _("Backup essential data only"),
            "models": ["my_app.model1", "my_app.model2"],
            "exclude_models_from_import": [],
            "exclude_fields": {"my_app.model1": ["user"]},  # fields stripped from the dump
        },
    },
    "RETENTION": {"MAX_BACKUPS": 30},  # for types without schedule.max_backups
    # Optional tuning (defaults shown)
    "TEMP_DIR_MAX_AGE_SECONDS": 6 * 60 * 60,  # temp dirs older than this are purged; keep above your longest backup
    "SCHEDULE_TASK_EXPIRES_SECONDS": 30 * 60,  # unconsumed beat ticks are dropped after this
    "PROCESS_TASK_EXPIRES_SECONDS": 60 * 60,  # queued backup tasks are dropped after this
    "PENDING_BACKUP_MAX_AGE_SECONDS": 60 * 60,  # a pending backup younger than this skips the next scheduled one
    # Never restored, whatever the type says (default shown): admin-portal's append-only audit trail refuses UPDATE
    # and DELETE, so a restore leaves the current trail as it is. Its rows stay in the backups.
    "RESTORE_SKIP_MODELS": ["admin_portal.auditevent", "admin_portal.auditoutbox"],
}
```
`settings.DEFAULT_EXCLUDE_MODELS` holds the default exclusion list.

5. Optional: keep backups in their own bucket with their own credentials. Empty or missing keys fall back to
the `AWS_*` settings. Download URLs are always signed. Without a bucket the admin still opens, shows a notice,
lists archives without download links and refuses to start backups and restores.
```python
S3_BACKUPS = {
    "access_key": environ.get("S3_BACKUPS_ACCESS_KEY", ""),
    "secret_key": environ.get("S3_BACKUPS_SECRET_KEY", ""),
    "bucket_name": environ.get("S3_BACKUPS_BUCKET_NAME", ""),
    "endpoint_url": environ.get("S3_BACKUPS_ENDPOINT_URL", ""),
    "region_name": environ.get("S3_BACKUPS_REGION_NAME", ""),
    "signature_version": environ.get("S3_BACKUPS_SIGNATURE_VERSION", "s3v4"),
    "addressing_style": environ.get("S3_BACKUPS_ADDRESSING_STYLE", "path"),
    "custom_domain": environ.get("S3_BACKUPS_CUSTOM_DOMAIN", ""),
}
```

## How backups run
- Creating a `Backup` (admin, schedule) queues `process_backup` on the `priority` queue. Fixtures use natural
  keys and are processed as a stream, so memory stays flat for large databases.
- Temp files live under `<tmp>/django_backups/`. Every run removes leftovers of killed workers.
- Queued ticks and tasks expire, so a backlog built up during an outage is not replayed all at once.
  A scheduled backup is skipped while one of the same type is pending.
- Schedules go into `CELERY_BEAT_SCHEDULE`. After `migrate` and whenever beat starts, the `backups-scheduled-*`
  PeriodicTask rows follow the configuration: rows of types without an enabled schedule are disabled, and enabled
  again when the schedule comes back.
- A failed restore keeps its error on the `Restore` record (Error column in the admin). Restores are not retried.

## Admin actions
- **Retry Backup** / **Retry Restore** (change form): run the task again in the web process and show the result.
- **Sync Backups from S3** (Backup list, needs the add permission): creates done records for archives in the
  backup storage that have none, e.g. after restoring the database from an older dump.

### Requirements
This module requires the `tasks` app from https://github.com/django-superapp/django-superapp-tasks and
django-storages with an S3 bucket (`S3_BACKUPS`, or the project's `AWS_*` settings) for the archives.

### Optional: multi-tenancy
The `multi_tenant` app from https://github.com/django-superapp/django-superapp-multi-tenant is optional. Backups and
restores get a `tenant` field and run per tenant only when that app is installed, `TENANT_MODEL` is set and
django-multitenant is importable; otherwise the integration is off and nothing of it is imported
(`superapp.apps.backups.tenancy`). Turning it on or off changes the models, so run `makemigrations backups` after.

## Management Commands

```bash
# Create backup
docker-compose run web python3 manage.py create_backup --file backups/backup.zip --backup-type all_models

# Restore backup
docker-compose run web python3 manage.py restore_backup --file backups/backup.zip --backup-type all_models
```

### Documentation
Run `django_superapp docs` to download the latest best practices.
