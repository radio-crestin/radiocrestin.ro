"""The audit trail: who did what, when and from where, in an append-only table (``AuditEvent``, models.py).

    services.py      record(): an entry from your code, for what an automatic entry can't say
    context.py       acting(): a command or background job names itself; record() without request
    labels.py        register_action_labels(): the names your action keys show on the page
    admin_mixin.py   automatic entries for admin saves, deletes and actions (``audit_admin = False`` turns them off)
    signals.py       automatic entries for sign-ins, sign-outs and failed sign-ins
    admin.py         the page, its permissions and its CSV export
    forwarding.py    sending the trail to syslog / a SIEM (``SUPERAPP_AUDIT_FORWARDING``)
"""

from .context import acting
from .labels import register_action_labels
from .models import Category, Result
from .services import record

__all__ = ["Category", "Result", "acting", "record", "register_action_labels"]
