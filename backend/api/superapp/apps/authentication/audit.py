"""Audit events through the admin portal's audit trail when it has one (admin-portal 0.4 and later); without it,
nothing is written and nothing fails."""

import logging

logger = logging.getLogger(__name__)

SUCCESS = "success"
DENIED = "denied"
FAILED = "failed"


def record(action: str, **kwargs) -> None:
    try:
        from superapp.apps.admin_portal.audit import record as audit_record
    except ImportError:
        return
    try:
        audit_record(action, **kwargs)
    except Exception as exc:  # noqa: BLE001 - the audit trail's failure never fails a sign-in
        logger.warning("Audit event %s not written: %s: %s", action, type(exc).__name__, exc)
