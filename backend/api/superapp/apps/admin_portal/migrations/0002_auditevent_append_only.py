"""The audit trail is append-only in PostgreSQL itself: a trigger refuses UPDATE and DELETE of audit rows for every
role, the table's owner included, so neither the application nor someone with its database password can rewrite or
remove the history. TRUNCATE is left alone (Django's flush and TransactionTestCase use it).

Other databases (SQLite in tests) get no trigger; the model and its queryset still refuse changes and deletes.
"""

from django.db import migrations

TABLE = "admin_portal_auditevent"

FORWARD = f"""
CREATE OR REPLACE FUNCTION admin_portal_auditevent_append_only() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    RAISE EXCEPTION 'The audit trail is append-only: % is not allowed.', TG_OP
        USING ERRCODE = 'insufficient_privilege';
END
$$;

DROP TRIGGER IF EXISTS admin_portal_auditevent_no_change ON {TABLE};
CREATE TRIGGER admin_portal_auditevent_no_change
    BEFORE UPDATE OR DELETE ON {TABLE}
    FOR EACH ROW EXECUTE FUNCTION admin_portal_auditevent_append_only();

REVOKE UPDATE, DELETE ON {TABLE} FROM PUBLIC;
"""

REVERSE = f"""
DROP TRIGGER IF EXISTS admin_portal_auditevent_no_change ON {TABLE};
DROP FUNCTION IF EXISTS admin_portal_auditevent_append_only();
"""


def forward(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(FORWARD, params=None)  # no placeholders: the SQL holds a literal %


def reverse(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(REVERSE, params=None)


class Migration(migrations.Migration):
    dependencies = [("admin_portal", "0001_initial")]

    operations = [migrations.RunPython(forward, reverse)]
