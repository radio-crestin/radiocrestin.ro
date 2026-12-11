"""Where an import's file waits between its preview and Confirm (ui/data_exchange.py).

django-import-export keeps the upload in a "tmp storage" between the two requests. Its default, a file in the web
container's temporary folder, breaks as soon as the project runs more than one web container (the Confirm lands on
another one) and its cache storage loses entries when the cache is full. `DatabaseStorage` keeps the file in a table
of its own (`admin_portal.ExchangeUpload`), so every web process reads the same, and needs no shared filesystem.

- Confirm removes the file; so does a preview with nothing to confirm (a file that can't be read, every row refused).
- A file left behind (a preview nobody confirmed) is removed after `SUPERAPP_IMPORT_UPLOAD_LIFETIME` seconds (default
  a day): each new upload removes the expired ones, and `manage.py clear_import_uploads` does it on demand (from cron,
  for a site where nobody imports for a long time). An expired file reads as gone (None).
- Names are random (uuid4), so a Confirm can't name another person's file.

admin_portal uses it for every SuperAppModelAdmin unless the project sets `IMPORT_EXPORT_TMP_STORAGE_CLASS` or an
admin its `tmp_storage_class`.

    storage = DatabaseStorage(read_mode="rb")
    storage.save(data)                  # bytes or text
    DatabaseStorage(name=storage.name, read_mode="r", encoding="utf-8-sig").read()  # text, or None once it is gone
"""

from __future__ import annotations

import datetime as dt
from typing import Any, Final
from uuid import uuid4

from django.conf import settings
from django.utils import timezone
from import_export.tmp_storages import BaseStorage

DEFAULT_LIFETIME: Final = 24 * 60 * 60  # seconds


def lifetime() -> dt.timedelta:
    """`SUPERAPP_IMPORT_UPLOAD_LIFETIME`: how long an upload waits for its Confirm (seconds)."""
    return dt.timedelta(seconds=int(getattr(settings, "SUPERAPP_IMPORT_UPLOAD_LIFETIME", None) or DEFAULT_LIFETIME))


def remove_expired() -> int:
    """Removes the uploads older than `lifetime()`; returns how many."""
    from superapp.apps.admin_portal.models import ExchangeUpload  # noqa: PLC0415

    removed, _by_model = ExchangeUpload.objects.filter(created_at__lt=timezone.now() - lifetime()).delete()
    return int(removed)


class DatabaseStorage(BaseStorage):  # type: ignore[misc]
    """django-import-export's tmp storage API (`save`, `read`, `remove`) on `ExchangeUpload` rows."""

    name: str | None  # set by BaseStorage.__init__ (untyped)

    def save(self, data: Any) -> None:
        from superapp.apps.admin_portal.models import ExchangeUpload  # noqa: PLC0415

        if not self.name:
            self.name = uuid4().hex
        raw = data.encode(self.encoding or "utf-8") if isinstance(data, str) else bytes(data)
        remove_expired()
        ExchangeUpload.objects.update_or_create(name=self.name, defaults={"data": raw, "size": len(raw)})

    def read(self) -> Any:
        """The file as it was saved (text in read mode "r", bytes otherwise), or None when it is gone: expired, or
        Confirm already used it."""
        from superapp.apps.admin_portal.models import ExchangeUpload  # noqa: PLC0415

        found = (
            ExchangeUpload.objects.filter(name=self.name or "", created_at__gte=timezone.now() - lifetime())
            .only("data")
            .first()
        )
        if found is None:
            return None
        raw = bytes(found.data)
        if "b" in (self.read_mode or ""):
            return raw
        return raw.decode(self.encoding or "utf-8")

    def remove(self) -> None:
        from superapp.apps.admin_portal.models import ExchangeUpload  # noqa: PLC0415

        ExchangeUpload.objects.filter(name=self.name or "").delete()
