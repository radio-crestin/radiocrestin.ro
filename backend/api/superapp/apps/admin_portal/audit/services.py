"""Writing to the audit trail: ``record(...)``, from anywhere.

    from superapp.apps.admin_portal.audit import Result, record

    record("invoices.send", request=request, obj=invoice)
    record("reports.export", details={"rows": 120})
    record("imports.run", result=Result.FAILED, details={"reason": "file too large"})

Action names are ``"<area>.<verb>"``. Never put secrets in ``details``: values under keys that look secret (password,
token, secret, api_key, ...) are replaced by "[redacted]", and ``details`` is bounded in size (long strings, long lists
and deep nesting are cut, and anything still larger than ``SUPERAPP_AUDIT_DETAILS_MAX_BYTES``, default 8192, is
replaced by a preview), so one entry can never stall forwarding or bloat the table.

Recording is one INSERT (two while forwarding is configured: the event and its outbox row, in one transaction), so it
works inside any caller's transaction: if the caller's transaction rolls back, a successful entry goes with it. A
denied or failed entry recorded inside a web request's transaction is written when the request ends instead
(audit/context.py): the refusal or error it records usually rolls that transaction back (``ATOMIC_REQUESTS``, the
admin's change form). Until then the returned event has no ``pk``.
"""

import functools
import ipaddress
import json
import logging
import re
from collections.abc import Mapping
from typing import Any

from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import router, transaction
from django.utils.module_loading import import_string

from .context import current
from .models import AuditEvent, AuditOutbox, Category, Result

logger = logging.getLogger("superapp.audit")

DEFAULT_DETAILS_MAX_BYTES = 8192
STRING_MAX = 1000
ITEMS_MAX = 100
DEPTH_MAX = 6
SECRET_KEY = re.compile(r"pass(word|phrase)?|secret|token|api[_-]?key|private[_-]?key|credential", re.IGNORECASE)
REDACTED = "[redacted]"


def details_max_bytes() -> int:
    return int(getattr(settings, "SUPERAPP_AUDIT_DETAILS_MAX_BYTES", DEFAULT_DETAILS_MAX_BYTES))


def _shrink(value: Any, depth: int = 0) -> Any:
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, str):
        return value if len(value) <= STRING_MAX else value[:STRING_MAX] + "…"
    if isinstance(value, Mapping):
        if depth >= DEPTH_MAX:
            return "…"
        shrunk = {}
        for index, (key, item) in enumerate(value.items()):
            if index == ITEMS_MAX:
                shrunk["…"] = f"{len(value) - ITEMS_MAX} more"
                break
            name = str(key)[:100]
            shrunk[name] = REDACTED if SECRET_KEY.search(name) else _shrink(item, depth + 1)
        return shrunk
    if isinstance(value, list | tuple | set | frozenset):
        if depth >= DEPTH_MAX:
            return "…"
        items = list(value)
        shrunk_items = [_shrink(item, depth + 1) for item in items[:ITEMS_MAX]]
        if len(items) > ITEMS_MAX:
            shrunk_items.append(f"… {len(items) - ITEMS_MAX} more")
        return shrunk_items
    # Dates, decimals, UUIDs, lazy translations, model instances: as the JSON encoder or str() writes them.
    try:
        encoded = json.loads(json.dumps(value, cls=DjangoJSONEncoder))
    except (TypeError, ValueError):
        encoded = str(value)
    return _shrink(encoded, depth) if isinstance(encoded, str) else encoded


def bound_details(details: Mapping[str, Any] | None, max_bytes: int | None = None) -> dict[str, Any]:
    """``details`` made safe to store and forward: secret-looking keys redacted, size bounded (finding L20)."""
    if not details:
        return {}
    limit = max_bytes if max_bytes is not None else details_max_bytes()
    shrunk = _shrink(dict(details))
    encoded = json.dumps(shrunk, cls=DjangoJSONEncoder, ensure_ascii=False).encode()
    if len(encoded) <= limit:
        return shrunk
    # Still too large: keep a preview that fits (a quarter of the limit leaves room for the JSON escaping).
    preview = encoded[: max(limit // 4, 0)].decode(errors="ignore")
    return {"truncated": True, "size": len(encoded), "preview": preview}


def _networks(setting: str) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    return [ipaddress.ip_network(item, strict=False) for item in getattr(settings, setting, ()) or ()]


def _ip(value: str | None) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address((value or "").strip())
    except ValueError:
        return None


def client_address(request: Any) -> str | None:
    """The client's address.

    ``REMOTE_ADDR``, unless the connection comes from a proxy listed in ``SUPERAPP_AUDIT_TRUSTED_PROXIES`` (networks,
    e.g. ``["10.0.0.0/24"]``): then the right-most ``X-Forwarded-For`` entry that is not itself a trusted proxy (the
    proxy appends the address it saw; entries further left are whatever the client sent). Without the setting the
    header is never believed. ``SUPERAPP_AUDIT_CLIENT_ADDRESS`` (a function's dotted path, taking the request) replaces
    this with the project's own answer.
    """
    resolver = getattr(settings, "SUPERAPP_AUDIT_CLIENT_ADDRESS", None)
    if resolver:
        return import_string(resolver)(request) or None
    meta = getattr(request, "META", {}) or {}
    remote = _ip(meta.get("REMOTE_ADDR"))
    trusted = _networks("SUPERAPP_AUDIT_TRUSTED_PROXIES")
    if remote is not None and trusted and any(remote in network for network in trusted):
        for entry in reversed((meta.get("HTTP_X_FORWARDED_FOR") or "").split(",")):
            address = _ip(entry)
            if address is None:
                break
            if not any(address in network for network in trusted):
                return str(address)
    return str(remote) if remote is not None else None


def forwarding_configured() -> bool:
    return bool(getattr(settings, "SUPERAPP_AUDIT_FORWARDING", None))


def _save(event: AuditEvent) -> None:
    """The event, and its outbox row while forwarding is configured, in one transaction."""
    if not forwarding_configured():
        event.save(force_insert=True)
        return
    with transaction.atomic(using=router.db_for_write(AuditEvent)):
        event.save(force_insert=True)
        AuditOutbox.objects.create(event=event)


def _held_until_the_request_ends(result: str, context: Any) -> bool:
    """A denied or failed entry recorded in a web request's open transaction, which that failure rolls back."""
    if result == Result.SUCCESS or context is None or context.request is None:
        return False
    return transaction.get_connection(router.db_for_write(AuditEvent)).in_atomic_block


def record(  # noqa: PLR0913 - keyword-only options
    action: str,
    *,
    category: str = Category.OTHER,
    request: Any = None,
    actor: Any = None,
    actor_label: str = "",
    obj: Any = None,
    object_type: str = "",
    object_id: str = "",
    object_label: str = "",
    result: str = Result.SUCCESS,
    source_address: str | None = None,
    details: Mapping[str, Any] | None = None,
) -> AuditEvent:
    """Append one event.

    ``request`` fills in the signed-in user and the client address; without it, the current request's (the
    middleware's context) or the actor of an ``acting`` block. ``obj`` fills in the object type, ID and label, and
    the entry then shows in that record's "Recent activity" (ui/timeline.py), with ``details["summary"]`` (one short
    sentence) under its label.
    """
    context = current()
    if request is None and context is not None:
        request = context.request
        if request is None:
            actor = actor if actor is not None else context.actor
            actor_label = actor_label or context.label
            source_address = source_address or context.address
    if request is not None:
        user = getattr(request, "user", None)
        if actor is None and user is not None and user.is_authenticated:
            actor = user
        source_address = source_address or client_address(request)
    if obj is not None:
        object_type = object_type or obj._meta.label_lower
        object_id = object_id or str(obj.pk)
        object_label = object_label or str(obj)
    fields = {
        "actor": actor if getattr(actor, "pk", None) is not None else None,
        "actor_label": (actor_label or (str(actor) if actor is not None else ""))[:254],
        "category": category,
        "action": action[:150],
        "object_type": object_type[:100],
        "object_id": str(object_id)[:100],
        "object_label": object_label[:255],
        "result": result,
        "source_address": source_address if _ip(source_address) is not None else None,
        "details": bound_details(details),
    }
    event = AuditEvent(**fields)
    if _held_until_the_request_ends(result, context):
        context.held.append(functools.partial(_save, event))
    else:
        _save(event)
    if context is not None:
        context.recorded += 1
    elif request is not None:
        request._superapp_audit_recorded = getattr(request, "_superapp_audit_recorded", 0) + 1
    # %r: names and IDs come from users; a newline in them must not start a forged log line.
    logger.info(
        "%r %s %s %s:%r from %s",
        event.actor_label or "-",
        event.action,
        event.result,
        event.object_type or "-",
        event.object_id or "-",
        event.source_address or "-",
    )
    return event
