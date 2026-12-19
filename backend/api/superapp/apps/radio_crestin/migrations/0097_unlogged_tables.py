"""Tables whose loss after a crash costs little are UNLOGGED: their writes skip the WAL (and so the
WAL archive of the backups). Postgres empties them after a crash, and a restore from the WAL backups
brings them back empty (the user's choice, December 2026):

- listening_sessions: rewritten every ~20 s per pod, rows deleted after 60 s idle; the next batch
  refills them.
- stations_now_playing_history: kept 7 days; lost on a crash (recently played, the ICY delay and
  lyrics timing measured from it start again from the next reports). Rewritten once, under a lock,
  when this migration runs.
- song_thumbnail_checks, usersessions_usersession: caches that refill themselves.
- django_celery_results_*: one row per task run, shown in the admin only (deleted after a day by
  Celery's own backend_cleanup).

No logged table references any of them (Postgres refuses that). Their id sequences become unlogged
with them, and start again with the emptied table.
"""
from django.conf import settings
from django.db import migrations

TABLES = (
    'listening_sessions', 'stations_now_playing_history', 'song_thumbnail_checks', 'usersessions_usersession',
    'django_celery_results_taskresult', 'django_celery_results_groupresult', 'django_celery_results_chordcounter',
)


def _set(schema_editor, persistence):
    connection = schema_editor.connection
    if connection.vendor != 'postgresql':
        return
    existing = set(connection.introspection.table_names())
    for table in TABLES:
        if table in existing:
            schema_editor.execute(f'ALTER TABLE {schema_editor.quote_name(table)} SET {persistence}')


def unlogged(apps, schema_editor):
    _set(schema_editor, 'UNLOGGED')


def logged(apps, schema_editor):
    _set(schema_editor, 'LOGGED')


class Migration(migrations.Migration):

    dependencies = [
        ('radio_crestin', '0096_song_fingerprint_index'),
        ('django_celery_results', '0011_taskresult_periodic_task_name'),
    ] + (
        # The authentication app installs usersessions only for database/cache sessions, not signed cookies.
        [('usersessions', '0003_alter_usersession_session_key')]
        if 'allauth.usersessions' in settings.INSTALLED_APPS else []
    )

    operations = [
        migrations.RunPython(unlogged, logged),
    ]
