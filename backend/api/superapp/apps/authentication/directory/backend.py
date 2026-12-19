"""The directory sign-in backend: the directory checks the password of a directory account.

- A local account's email never reaches the directory, and a directory account never signs in with a password stored
  here (``User.check_password`` is False for it).
- The entry is found with the service account (the user filter, the email escaped); exactly one entry, then the
  password is checked by binding as that entry, then its account state (Active Directory) and its groups: only
  members of a mapped group sign in, with the highest role of their mapped groups.
- An account belongs to the directory object it first signed in as (``directory_object_id``); another object with the
  same email (deleted and made again, a reused mailbox) is refused until an administrator forgets the old one.
- The first sign-in makes the account (``source = "directory"``, no usable password); superusers are never made from
  the directory.
- Directory sign-in on but not usable (incomplete settings, the directory down) is a failed sign-in like a wrong
  password, never a 500, and the sign-in page says nothing about it (that would tell local emails from others); the
  log and the health check say what is wrong.
- Directory sign-in off (``SUPERAPP_DIRECTORY_SIGN_IN``): no directory is asked and nobody signs in here. The backend
  stays installed so the sessions it signed in are still read, and ended (live.py).

Timing: while directory sign-in is on, a failed password sign-in that didn't ask the directory (a local email) waits
until it took as long as the failed ones that did (the median of the last 20 of this process, at most ``PAD_CAP``
seconds, ``PAD_START`` before the first), so the directory's round trip doesn't tell local emails from others.
"""

from __future__ import annotations

import logging
import statistics
import time
from collections import deque
from typing import Final

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import BaseBackend

from .. import audit
from . import client
from .config import load
from .standing import judge
from .state import first_text, lowered

logger = logging.getLogger(__name__)

PAD_CAP: Final = 2.0
PAD_START: Final = 1.0
_TIMES: Final[deque[float]] = deque(maxlen=20)
STARTED: Final = "_superapp_signin_started"
ASKED: Final = "_superapp_signin_asked_directory"
VERIFIED: Final = "_superapp_directory_verified"  # the account whose directory password this request checked


def other_object(stored: str, found: str | None) -> bool:
    """True when an account pinned to a directory object meets another one, or one that can't be told."""
    return bool(stored) and found != stored


class DirectoryBackend(BaseBackend):
    def authenticate(self, request, username=None, password=None, email=None, **kwargs):
        if request is not None:  # the first backend: the sign-in starts now (for the padding)
            setattr(request, STARTED, time.monotonic())
        email = (email or username or "").strip()
        if not email or not password:
            return None
        user_model = get_user_model()
        existing = user_model._default_manager.filter(email__iexact=email).first()
        if existing is not None and not existing.is_directory_account:
            return None  # a local account: the directory is never asked
        try:
            config, issues = load()
        except Exception as exc:  # noqa: BLE001 - a broken install: local accounts still sign in
            config, issues = None, [f"{type(exc).__name__}: {exc}"]
        if config is None:
            if issues:
                logger.warning("Directory sign-in refused: not usable (%s)", "; ".join(issues))
            return None
        if request is not None:
            setattr(request, ASKED, True)
        connection = None
        try:
            connection = client.service_connection(config)
            found = client.find_users(connection, config, email)
            if len(found) != 1:
                logger.info("Directory sign-in refused: %s entries for the email", len(found) or "no")
                return None
            entry = found[0]
            if not client.password_ok(config, entry.dn, password):
                return None
            result = judge(connection, config, entry)
        except client.DirectoryUnreachable as exc:
            logger.warning("Directory sign-in refused: the directory can't be asked (%s)", exc)
            return None
        finally:
            client.close(connection)
        if not result.ok:
            logger.info("Directory sign-in of %s refused: %s", email, result.reason)
            audit.record(
                "auth.directory_refused",
                request=request,
                actor=existing,
                result=audit.DENIED,
                details={"email": email, "reason": result.reason},
            )
            return None
        user = self._account(request, existing, email, result)
        if user is None or not user.is_active:
            return None
        if request is not None:
            setattr(request, VERIFIED, user.pk)
        return user

    def _account(self, request, existing, email, result):
        user_model = get_user_model()
        attrs = lowered(result.attrs)
        mail = first_text(attrs, "mail") or ""
        if existing is None and mail and mail.lower() != email.lower():
            existing = user_model._default_manager.filter(email__iexact=mail).first()
            if existing is not None and not existing.is_directory_account:
                return None  # the entry's mail belongs to a local account
        if existing is not None and other_object(existing.directory_object_id, result.object_id):
            logger.warning(
                "Directory sign-in of %s refused: another directory object (%s, pinned %s)",
                existing.email,
                result.object_id or "none",
                existing.directory_object_id,
            )
            audit.record(
                "auth.directory_other_object",
                request=request,
                actor=existing,
                obj=existing,
                result=audit.DENIED,
                details={"email": existing.email, "pinned": existing.directory_object_id, "found": result.object_id},
            )
            return None
        user = existing or user_model(email=email if not mail or mail.lower() == email.lower() else mail)
        before = user.role if user.pk else None
        user.source = "directory"
        user.role = result.role
        user.first_name = first_text(attrs, "givenName") or user.first_name or ""
        user.last_name = first_text(attrs, "sn") or user.last_name or ""
        if result.object_id:
            user.directory_object_id = result.object_id
        else:
            logger.warning("Directory sign-in of %s: the entry names no object ID (objectGUID, entryUUID)", email)
        if user.pk is None or user.has_usable_password():
            user.set_unusable_password()  # once: a new one each time would end the account's other sessions
        user.save()
        if before is not None and before != user.role:
            audit.record(
                "auth.directory_role_changed",
                request=request,
                actor=user,
                obj=user,
                details={"email": user.email, "from": before, "to": user.role},
            )
        return user

    def get_user(self, user_id):
        user_model = get_user_model()
        return user_model._default_manager.filter(pk=user_id, is_active=True).first()


def pad_failed_signin(sender, credentials, request=None, **kwargs):
    """Django's user_login_failed: a failed password sign-in while directory sign-in is on. One that asked the
    directory is timed; one that didn't waits until it took as long as those do."""
    started = getattr(request, STARTED, None)
    if started is None or "password" not in (credentials or {}):
        return
    if getattr(request, ASKED, False):
        _TIMES.append(time.monotonic() - started)
        return
    try:
        from .config import enabled

        on = enabled()
    except Exception:  # noqa: BLE001 - not readable: the directory wasn't asked either
        on = False
    if on:
        floor = min(PAD_CAP, statistics.median(_TIMES) if _TIMES else PAD_START)
        time.sleep(max(0.0, started + floor - time.monotonic()))
