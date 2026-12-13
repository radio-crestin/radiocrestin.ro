"""The admin portal's health check (the health app finds every app's ``health.py``): the file storage.

One check, ``storage`` ("File storage"), not critical (``/readyz`` doesn't run it). A project that doesn't want it
calls ``unregister("storage")`` (from ``superapp.apps.health``) in its own app's ``ready()``.

Read-only: one ``exists()`` call on the default storage (a HEAD request on S3 with django-storages), nothing written.
It passes when the storage answers and accepts the credentials, found or not. On S3 a missing object answers 404 only
with ``s3:ListBucket``; without it S3 answers 403 and the check fails, so either allow it or point
``SUPERAPP_HEALTH_STORAGE_PROBE_KEY`` at an object that exists (it must then be found). The message names no host and
no error text; the log has them.

Without the health app (``superapp.apps.health``) nothing is registered.
"""

from __future__ import annotations

import logging

from django.conf import settings
from django.core.files.storage import storages
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

logger = logging.getLogger(__name__)

try:
    from superapp.apps.health import Finding, check
except ImportError:  # the health app isn't installed: nothing to register
    check = None

READ_PROBE_NAME = "health-probes/read-probe.txt"  # asked for, never written


def storage_finding(backend) -> Finding:
    key = getattr(settings, "SUPERAPP_HEALTH_STORAGE_PROBE_KEY", None)
    try:
        found = backend.exists(key or READ_PROBE_NAME)
    except Exception:  # noqa: BLE001 - any storage backend's errors
        logger.warning("Health check: the file storage doesn't answer", exc_info=True)
        return Finding.fail(
            _("The file storage doesn't answer: uploads and downloads will fail."),
            _("Check the storage settings and credentials; the log says why."),
        )
    if key and not found:
        return Finding.warn(
            _("The probe file (SUPERAPP_HEALTH_STORAGE_PROBE_KEY) wasn't found."),
            _("Check the storage settings, or put the probe file back."),
        )
    return Finding.ok(_("The file storage answers (%(backend)s).") % {"backend": type(backend).__name__})


if check is not None:

    @check("storage", gettext_lazy("File storage"), order=-30)
    def storage() -> Finding:
        return storage_finding(storages["default"])
