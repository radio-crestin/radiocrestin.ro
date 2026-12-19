"""Health checks of the tasks app (found by the health app, ``superapp.apps.health``):

- ``celery-broker`` (critical): the broker accepts a connection. Without it nothing can be queued, so the pages and
  actions that queue tasks fail.
- ``celery-workers``: a worker answers a ping. Without one, queued tasks wait; the site still works.

Both are fast: one connection with a 1 second connect timeout, and a ping that returns at the first answer (it waits
its full second only when no worker answers). Neither names a host or an error text; the log has them. Skipped when
tasks run eagerly (``CELERY_TASK_ALWAYS_EAGER``): there is no broker to ask.
"""

from __future__ import annotations

import logging

from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

logger = logging.getLogger(__name__)

try:
    from superapp.apps.health import Finding, check
except ImportError:  # the health app isn't installed: nothing to register
    check = None

CONNECT_TIMEOUT = 1.0  # seconds to reach the broker
PING_TIMEOUT = 1.0  # seconds to wait for a worker's answer


def celery_app():
    from .celery_entrypoint import celery_app as app

    return app


def _connect(app):
    """A new broker connection, connected (raises when the broker doesn't answer). The caller releases it."""
    connection = app.connection_for_write(connect_timeout=CONNECT_TIMEOUT)
    try:
        connection.ensure_connection(max_retries=1, interval_start=0, interval_step=0, timeout=CONNECT_TIMEOUT)
    except Exception:
        connection.release()
        raise
    return connection


def _not_configured(app) -> Finding | None:
    if app.conf.task_always_eager:
        return Finding.skipped(_("Tasks run right away in the web process (CELERY_TASK_ALWAYS_EAGER): no broker."))
    if not app.conf.broker_url:
        return Finding.fail(
            _("No task broker is configured: background tasks can't be queued."),
            _("Set CELERY_BROKER_URL (or REDIS_BROKER_URL) in .env."),
        )
    return None


BROKER_DOWN = gettext_lazy("The task broker doesn't answer: background tasks can't be queued.")
BROKER_FIX = gettext_lazy("Check that the broker (e.g. Redis) runs and that this service may reach it.")


def broker_finding(app) -> Finding:
    found = _not_configured(app)
    if found is not None:
        return found
    try:
        _connect(app).release()
    except Exception:  # noqa: BLE001 - connection errors of any transport
        logger.warning("Health check: the Celery broker doesn't answer", exc_info=True)
        return Finding.fail(BROKER_DOWN, BROKER_FIX)
    return Finding.ok(_("The task broker answers."))


def workers_finding(app) -> Finding:
    found = _not_configured(app)
    if found is not None:
        return found
    try:
        connection = _connect(app)
    except Exception:  # noqa: BLE001
        logger.warning("Health check: the Celery broker doesn't answer, no worker can be asked", exc_info=True)
        return Finding.fail(_("The workers can't be asked: the task broker doesn't answer."), BROKER_FIX)
    try:
        replies = app.control.ping(timeout=PING_TIMEOUT, limit=1, connection=connection)
    except Exception:  # noqa: BLE001
        logger.warning("Health check: the Celery workers can't be pinged", exc_info=True)
        return Finding.fail(_("The workers can't be asked."), _("The web log says why."))
    finally:
        connection.release()
    if not replies:
        return Finding.fail(
            _("No background worker answered: queued tasks wait until one runs."),
            _("Start the worker service (make start-docker) and look at its log (make worker-logs)."),
        )
    return Finding.ok(_("A worker answers."))


if check is not None:

    @check("celery-broker", gettext_lazy("Task broker"), critical=True, order=-40)
    def celery_broker() -> Finding:
        return broker_finding(celery_app())

    @check("celery-workers", gettext_lazy("Background workers"), order=-35)
    def celery_workers() -> Finding:
        return workers_finding(celery_app())
