"""``manage.py truncate_all_models <app_label>``: delete every row of every model of one app, without asking.

Deletes through the ORM (cascades and delete signals run), not SQL ``TRUNCATE``, and not in one transaction: when a
model refuses (the audit trail's ``AuditEvent`` in ``admin_portal``), the models before it are already empty.
"""

from django.apps import apps
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Truncate all models of a specified app"

    def add_arguments(self, parser):
        parser.add_argument("app_name", type=str, help="Name of the Django app")

    def handle(self, *args, **kwargs):
        app_name = kwargs["app_name"]
        app_models = apps.get_app_config(app_name).get_models()

        for model in app_models:
            model.objects.all().delete()

        self.stdout.write(self.style.SUCCESS("All models truncated successfully."))
