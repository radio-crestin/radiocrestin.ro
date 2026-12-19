"""Move a database from our own authentication migrations to the ones the authentication app ships.

Until the superapp-labs update, this project had one migration of its own for the authentication app, a squashed
0001_initial whose tables are those of the app's 0001-0006. The app now ships its chain (0001-0011), and its 0001 has
the same name as ours, so `migrate` would run the app's 0002-0006 against tables that already have their columns and
fail. This marks them as applied without running them (`migrate authentication 0006 --fake`), once, then `migrate`
applies 0007 onwards. run-migrations.sh calls it before `migrate`; on any other database it does nothing.
"""

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import connection
from django.db.migrations.recorder import MigrationRecorder

APP = "authentication"
OURS = "0001_initial"
FIRST_SHIPPED = "0002_initial"
LAST_ALREADY_CREATED = "0006_alter_user_options_user_organization_users"
# A column of the app's 0005, which our 0001 created as well: the tables really are at 0006.
USER_TABLE, COLUMN_OF_0005 = "authentication_user", "checkout_phone_number"


def needs_adopting() -> bool:
    applied = {name for app, name in MigrationRecorder(connection).applied_migrations() if app == APP}
    return OURS in applied and FIRST_SHIPPED not in applied


def tables_are_at_0006() -> bool:
    with connection.cursor() as cursor:
        columns = connection.introspection.get_table_description(cursor, USER_TABLE)
    return any(column.name == COLUMN_OF_0005 for column in columns)


class Command(BaseCommand):
    help = "Mark the authentication app's 0002-0006 as applied on a database made by this project's own 0001."

    def handle(self, *args, **options):
        if not needs_adopting():
            self.stdout.write("authentication: nothing to adopt.")
            return
        if not tables_are_at_0006():
            raise SystemExit(f"authentication: {USER_TABLE} lacks {COLUMN_OF_0005}; not faking anything, check by hand.")
        call_command("migrate", APP, LAST_ALREADY_CREATED, fake=True, verbosity=options["verbosity"])
        self.stdout.write(self.style.SUCCESS(f"authentication: 0002-0006 marked as applied (up to {LAST_ALREADY_CREATED})."))
