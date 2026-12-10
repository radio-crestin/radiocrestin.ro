"""``manage.py clear_import_uploads``: remove import files whose preview was never confirmed (README.md "Import and
export").

Every new import removes the expired ones itself; run this from cron on a site where nobody imports for a long time,
so a file never waits longer than ``SUPERAPP_IMPORT_UPLOAD_LIFETIME``.
"""

from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand

from ...ui.upload_store import lifetime, remove_expired


class Command(BaseCommand):
    help = "Remove import files older than SUPERAPP_IMPORT_UPLOAD_LIFETIME whose preview was never confirmed."

    def handle(self, *args: Any, **options: Any) -> None:
        removed = remove_expired()
        hours = lifetime().total_seconds() / 3600
        self.stdout.write(f"Removed {removed} import upload(s) older than {hours:g} hours.")
