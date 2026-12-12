"""Who acts, and from where, without passing ``request`` around.

``AuditContextMiddleware`` (in MIDDLEWARE right after Django's AuthenticationMiddleware) puts each web request in a
context, so ``record()`` called without ``request`` (from a service, a signal handler) still names the signed-in user
and the client's address. Management commands and background jobs name themselves::

    with acting(label="nightly-sync"):
        record("sync.done", details={"rows": 120})

The context also counts the entries recorded in it: an automatic admin entry is written only when the code behind the
page recorded none during that save (it says it better), so a change never gets two entries.

A denied or failed entry recorded inside the request's transaction is held in the context and written when the
request ends (``AuditContextMiddleware``): the failure it records usually rolls that transaction back
(``ATOMIC_REQUESTS``, the admin's change form), and the entry must not go with it.
"""

import contextlib
import logging
from collections.abc import Callable, Iterator
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("superapp.audit")


@dataclass
class AuditContext:
    request: Any = None  # a web request: its user and address are read when recording
    actor: Any = None  # else this user (None: a process, named by label)
    label: str = ""  # e.g. "worker"
    address: str | None = None
    recorded: int = 0  # entries recorded in this context so far
    held: list[Callable[[], Any]] = field(default_factory=list)  # entries to write when the request ends


_CURRENT: ContextVar[AuditContext | None] = ContextVar("superapp_audit_context", default=None)


def current() -> AuditContext | None:
    return _CURRENT.get()


@contextlib.contextmanager
def acting(actor: Any = None, *, label: str = "", address: str | None = None) -> Iterator[AuditContext]:
    """Record as this actor (a user, or a process named by ``label``) until the block ends."""
    token = _CURRENT.set(AuditContext(actor=actor, label=label, address=address))
    try:
        yield _CURRENT.get()
    finally:
        _CURRENT.reset(token)


def recorded(request: Any = None) -> int:
    """How many entries the current request (or ``acting`` block) recorded so far."""
    context = _CURRENT.get()
    if context is not None:
        return context.recorded
    return getattr(request, "_superapp_audit_recorded", 0)


class AuditContextMiddleware:
    """Every web request runs in its own audit context; it never carries over to the next request. Its held entries
    are written once the view's transaction is over, committed or rolled back."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        context = AuditContext(request=request)
        token = _CURRENT.set(context)
        try:
            return self.get_response(request)
        finally:
            _CURRENT.reset(token)
            _write_held(context)


def _write_held(context: AuditContext) -> None:
    for write in context.held:
        try:
            write()
        except Exception:  # the response is ready: log the lost entry rather than fail the request
            logger.exception("An audit entry could not be written after the request")
