"""How long a request took and what the database did for it.

Adds a ``Server-Timing`` header (``db;desc="12 queries";dur=8.4, total;dur=31.0``), shown in the
browser's network panel, and logs a warning on this module's logger
(``superapp.apps.admin_portal.middleware.server_timing``) for every request slower than
``SUPERAPP_SERVER_TIMING_SLOW_MS`` (default 500 ms; ``None`` turns the log off) with its query count.

The header goes only to superusers (and to everyone when ``DEBUG`` is on): other visitors, staff included (a
project may make its partners staff), learn nothing about the work behind a page. Override ``shows_timing`` in a
subclass for other rules.
Queries are counted with Django's ``connection.execute_wrapper`` on every database connection, in
the thread that handles the request.

The admin portal adds the middleware to MIDDLEWARE, right after the security middleware.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from contextlib import ExitStack
from typing import Any

from django.conf import settings
from django.db import connections
from django.http import HttpRequest, HttpResponseBase

logger = logging.getLogger(__name__)
DEFAULT_SLOW_MS = 500


class QueryCounter:
    """An execute wrapper that counts the queries of one request and their time."""

    def __init__(self) -> None:
        self.count = 0
        self.seconds = 0.0

    def __call__(self, execute: Callable[..., Any], sql: str, params: Any, many: bool, context: Any) -> Any:
        started = time.perf_counter()
        try:
            return execute(sql, params, many, context)
        finally:
            self.count += 1
            self.seconds += time.perf_counter() - started


class ServerTimingMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponseBase]) -> None:
        self.get_response = get_response
        self.slow_ms = getattr(settings, "SUPERAPP_SERVER_TIMING_SLOW_MS", DEFAULT_SLOW_MS)

    def shows_timing(self, request: HttpRequest) -> bool:
        """Whether this response may carry the Server-Timing header."""
        if settings.DEBUG:
            return True
        user = getattr(request, "user", None)
        # Superusers, not every staff account: a project's outside users (partners, clients) may be staff too.
        return bool(user is not None and user.is_authenticated and getattr(user, "is_superuser", False))

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        queries = QueryCounter()
        started = time.perf_counter()
        with ExitStack() as stack:
            for connection in connections.all():
                stack.enter_context(connection.execute_wrapper(queries))
            response = self.get_response(request)
        total_ms = (time.perf_counter() - started) * 1000
        db_ms = queries.seconds * 1000
        if self.shows_timing(request):
            response["Server-Timing"] = f'db;desc="{queries.count} queries";dur={db_ms:.1f}, total;dur={total_ms:.1f}'
        if self.slow_ms is not None and total_ms > self.slow_ms:
            # %r: the path is decoded from the URL, so %0A / %0D would otherwise start a forged log line.
            logger.warning(
                "Slow request: %s %r took %.0f ms, %d queries (%.0f ms in the database)",
                request.method,
                request.path,
                total_ms,
                queries.count,
                db_ms,
            )
        return response
