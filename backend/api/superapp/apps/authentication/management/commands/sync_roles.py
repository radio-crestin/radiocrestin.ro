from django.core.management.base import BaseCommand

from ... import roles


class Command(BaseCommand):
    help = (
        "Make each role's group exactly what SUPERAPP_ROLES declares (its permissions and members). Runs after every "
        "migrate too; --dry-run only shows what would change."
    )

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Show what would change, change nothing.")

    def handle(self, *args, dry_run=False, **options):
        if not roles.enabled() and not dry_run:
            self.stdout.write("No roles declared (SUPERAPP_ROLES); groups of former roles are removed.")
        report = roles.sync(dry_run=dry_run)
        for name in report.created_groups:
            self.stdout.write(f"group {name}: {'would be created' if dry_run else 'created'}")
        for old, new in report.renamed_groups:
            self.stdout.write(f"group {old}: {'would be renamed' if dry_run else 'renamed'} to {new}")
        for name in report.retired_groups:
            self.stdout.write(f"group {name}: role no longer declared, {'would be removed' if dry_run else 'removed'}")
        for role in roles.configured():
            added, removed = report.added.get(role.key, []), report.removed.get(role.key, [])
            self.stdout.write(
                f"{role.key} ({role.group_name}): {report.members.get(role.key, 0)} accounts, "
                f"+{len(added)} -{len(removed)} permissions"
            )
            for name in added:
                self.stdout.write(f"  + {name}")
            for name in removed:
                self.stdout.write(f"  - {name}")
        if dry_run:
            self.stdout.write("Dry run: nothing changed." if report.changed else "Nothing to change.")
