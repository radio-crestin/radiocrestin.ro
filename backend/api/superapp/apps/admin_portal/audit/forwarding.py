"""Forwarding the audit trail to a syslog server or SIEM, without ever skipping an event.

Configured with ``SUPERAPP_AUDIT_FORWARDING`` (off when unset)::

    SUPERAPP_AUDIT_FORWARDING = {
        "host": "siem.example.com",
        "port": 6514,
        "protocol": "tls",            # "tls" (default), "tcp" or "udp"
        "ca_file": "/etc/ssl/siem-ca.pem",  # tls: the CA that signed the server's certificate (default: system CAs)
        "tag": "superapp-audit",      # the syslog tag receivers filter on
        "timeout": 10,
    }

While it is set, ``record()`` adds an outbox row for each event in the same transaction as the event.
``forward_all()`` sends the outbox in batches (``forward_pending()``), in order, and deletes the rows only after their
batch went out. Run it with ``manage.py forward_audit_events --loop 5`` as a sidecar, or call it from a periodic task
(Celery beat). An event committed late (its transaction began before others but committed after them) is still in the
outbox when the next run looks: nothing is skipped (finding M11; a cursor over the event IDs would have moved past it).
Several forwarders may run: each locks its batch (``SKIP LOCKED``). A failure leaves the batch in the outbox for the
next run. Rows queued before forwarding was turned off stay queued, and go out once it is on again. tcp and tls use
RFC 6587 octet counting, so a message may hold any character; udp is for old servers only: a lost datagram is lost for
good.
"""

import contextlib
import json
import logging
import socket
import ssl
from typing import Any

from django.conf import settings
from django.db import transaction

from .models import AuditEvent, AuditOutbox

logger = logging.getLogger("superapp.audit.forwarding")

BATCH = 500
# syslog priority: facility "user" (1) * 8 + severity "informational" (6).
PRIORITY = 14
PROTOCOLS = ("tls", "tcp", "udp")


def config() -> dict[str, Any] | None:
    value = getattr(settings, "SUPERAPP_AUDIT_FORWARDING", None)
    if not value:
        return None
    found = {"port": 6514, "protocol": "tls", "ca_file": None, "tag": "superapp-audit", "timeout": 10, **value}
    if found["protocol"] not in PROTOCOLS:
        raise ValueError(f"SUPERAPP_AUDIT_FORWARDING protocol must be one of {', '.join(PROTOCOLS)}")
    if not found.get("host"):
        raise ValueError("SUPERAPP_AUDIT_FORWARDING needs a host")
    return found


def line(event: AuditEvent, tag: str) -> str:
    return f"{tag}: " + json.dumps(
        {
            "id": event.pk,
            "at": event.at.isoformat(),
            "actor": event.actor_label,
            "actor_id": event.actor_id,
            "category": event.category,
            "action": event.action,
            "object_type": event.object_type,
            "object_id": event.object_id,
            "object": event.object_label,
            "result": event.result,
            "source": event.source_address,
            "details": event.details,
        },
        ensure_ascii=False,
        default=str,
    )


def frame(text: str) -> bytes:
    """RFC 6587 octet counting: "<length> <message>"."""
    message = f"<{PRIORITY}>{text}".encode()
    return f"{len(message)} ".encode() + message


def send(lines: list[str], cfg: dict[str, Any]) -> None:
    """Send the lines; raises when the server can't be reached or the connection breaks."""
    host, port, timeout = cfg["host"], int(cfg["port"]), float(cfg["timeout"])
    if cfg["protocol"] == "udp":
        family, kind, proto, _name, address = socket.getaddrinfo(host, port, type=socket.SOCK_DGRAM)[0]
        with socket.socket(family, kind, proto) as udp:
            udp.settimeout(timeout)
            for text in lines:
                udp.sendto(f"<{PRIORITY}>{text}".encode(), address)
        return
    with socket.create_connection((host, port), timeout=timeout) as raw:
        conn: socket.socket = raw
        if cfg["protocol"] == "tls":
            context = ssl.create_default_context(cafile=cfg.get("ca_file") or None)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            conn = context.wrap_socket(raw, server_hostname=host)
        conn.sendall(b"".join(frame(text) for text in lines))
        if isinstance(conn, ssl.SSLSocket):
            with contextlib.suppress(OSError):
                conn = conn.unwrap()  # TLS close_notify: the server reads up to the last message
        conn.shutdown(socket.SHUT_WR)
        # Read until the server closes (or the timeout): closing with unread data resets the connection, and the
        # server could lose what it had not read yet.
        with contextlib.suppress(OSError):
            while conn.recv(4096):
                pass


def forward_pending(batch: int = BATCH) -> int:
    """Send one batch of the outbox in order; the number sent (0: nothing to do or forwarding is off)."""
    cfg = config()
    if cfg is None:
        return 0
    with transaction.atomic():
        pending = list(
            AuditOutbox.objects.select_for_update(skip_locked=True, of=("self",))
            .select_related("event")
            .order_by("id")[:batch]
        )
        if not pending:
            return 0
        send([line(row.event, cfg["tag"]) for row in pending], cfg)
        AuditOutbox.objects.filter(pk__in=[row.pk for row in pending]).delete()
    logger.info("%d audit event(s) forwarded to %s:%s", len(pending), cfg["host"], cfg["port"])
    return len(pending)


def forward_all(batch: int = BATCH) -> int:
    """Send batches until the outbox is empty; the number sent."""
    total = 0
    while sent := forward_pending(batch):
        total += sent
        if sent < batch:
            break
    return total
