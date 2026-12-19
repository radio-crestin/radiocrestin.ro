"""Stored passkeys read by their shape (passkey_read.stored) wherever allauth reads them.

allauth reads every passkey of an account at each second-factor step, confirmation and passkey sign-in, with fido2's
converters. A row stored before the shape checks (or written by hand) may hold a number where bytes belong, which fido2
turns into that many bytes each time, or a key that can't check a signature, which breaks the step for the whole
account. ``install`` (apps.py) puts readers in allauth's place that leave such a row out, with a warning naming it.

The names replaced are looked up on allauth's side first, with the kind they must be (a function, a property): a later
allauth that renamed or changed one stops the start with an error naming it, before anything is replaced, so the
checks are never silently skipped.
"""

from __future__ import annotations

import inspect
import logging
from typing import Any

from django.core.exceptions import ValidationError

from .passkey_read import UNREADABLE, stored, stored_key

logger = logging.getLogger(__name__)

# What reading a stored passkey that can't answer raises: allauth's own refusal and the kinds an answer raises.
STORED_UNREADABLE = (ValidationError, *UNREADABLE)


def _stored_answer(authenticator: Any) -> Any:
    """What a passkey row keeps of the answer that added it (allauth's layout: ``data["credential"]``)."""
    data = authenticator.data
    return data.get("credential") if isinstance(data, dict) else None


def key_of(authenticator: Any, *, say: bool = True) -> Any:
    """The stored passkey's key and id (fido2's credential data), or None for a row that can't answer: logged (unless
    ``say`` is False) and left out."""
    try:
        return stored_key(_stored_answer(authenticator))
    except STORED_UNREADABLE as exc:
        if say:
            logger.warning(
                "Passkey %s of account %s can't be read (%s): left out. Remove it, or reset the account's second "
                "factor.",
                authenticator.pk,
                authenticator.user_id,
                type(exc).__name__,
            )
        return None


def answers(authenticator: Any) -> bool:
    """Whether this passkey row can answer (its stored key reads). Silent."""
    return key_of(authenticator, say=False) is not None


def _keys(user: Any) -> list[tuple[Any, Any]]:
    from allauth.mfa.models import Authenticator

    rows = Authenticator.objects.filter(user_id=user.pk, type=Authenticator.Type.WEBAUTHN)
    return [(row, key) for row in rows if (key := key_of(row))]


def get_credentials(user: Any) -> list[Any]:
    """allauth's ``get_credentials``, leaving out rows that can't be read."""
    return [key for _row, key in _keys(user)]


def get_authenticator_by_credential_id(user: Any, credential_id: bytes) -> Any:
    """allauth's ``get_authenticator_by_credential_id``, leaving out rows that can't be read."""
    return next((row for row, key in _keys(user) if key.credential_id == credential_id), None)


def _authenticator_data(wrapped: Any) -> Any:
    """allauth's ``WebAuthn.authenticator_data``: the stored answer read by its shape first."""
    return stored(_stored_answer(wrapped.instance)).response.attestation_object.auth_data


def _replacements() -> list[tuple[Any, str, Any]]:
    from allauth.mfa.webauthn.internal import auth

    return [
        (auth, "get_credentials", get_credentials),
        (auth, "get_authenticator_by_credential_id", get_authenticator_by_credential_id),
        (auth.WebAuthn, "authenticator_data", property(_authenticator_data)),
    ]


def install() -> None:
    replaced = _replacements()
    for owner, name, ours in replaced:
        theirs = inspect.getattr_static(owner, name, None)
        if isinstance(ours, property):
            kind, fits = "a property", isinstance(theirs, property)
        else:
            kind, fits = "a function", inspect.isfunction(theirs)
        if not fits:
            where = owner.__name__ if inspect.ismodule(owner) else f"{owner.__module__}.{owner.__qualname__}"
            msg = (
                f"{where}.{name} is gone or no longer {kind}: this django-allauth version is not supported by the "
                "authentication app's passkey checks (passkey_stored.py)."
            )
            raise RuntimeError(msg)
    for owner, name, ours in replaced:
        setattr(owner, name, ours)
