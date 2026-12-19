"""A passkey answer's shape, read by our own code before fido2 and allauth parse it.

fido2 (2.2) builds its objects from the posted JSON with converters that take whatever is there:

- a value where base64url text belongs becomes ``bytes(value)``: for a NUMBER that is that many zero bytes.
  ``"clientDataJSON": 300000000`` in an answer of about 200 characters takes 300 MB before anything is refused. The
  same holds for ``rawId``, ``authenticatorData``, ``signature``, ``userHandle``, ``attestationObject``, the
  ``challenge`` inside the client data and ``authData`` inside the attestation object;
- its CBOR reader calls itself once per level of nesting and stops at the interpreter's limit: 500 levels fit into
  about 1 KB.

allauth reads the answer with those converters first thing, on the passkey sign-in form even without a session and
before any rate limit. So every form that takes an answer (forms.py) calls ``read_use`` or ``read_new`` first: they
raise one of ``UNREADABLE`` for anything that is not the shape below, and only then let fido2's own parse run.

- ``rawId``, ``signature``, ``authenticatorData``, ``attestationObject``: base64url text only; ``userHandle``: text or
  none;
- the client data: base64url text of a JSON object whose ``type``, ``origin`` and ``challenge`` are text;
- the attestation object: CBOR nested at most ``NESTING_MAX`` levels, whose ``authData`` is bytes;
- the CBOR inside the authenticator data (a new key, extension outputs): at most ``NESTING_MAX`` levels, counted in a
  loop, never left to the recursion limit;
- ``clientExtensionResults``: an object or absent (nothing in it is converted).

A new passkey's key must also be of a kind the registration offered, an RSA key of 2048 to 8192 bits, and able to
check a signature (fido2 accepts any of that when no attestation is asked for). A stored passkey is read the same way
(passkey_stored.py), so a row stored before these checks can't take memory or break the account's other passkeys.
"""

from __future__ import annotations

import base64
import json
import logging
import struct
from typing import Any, Final

from allauth.mfa.webauthn.internal import auth as allauth_passkeys
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from fido2 import cbor
from fido2.cose import PS256, RS1, RS256

logger = logging.getLogger(__name__)

# What reading an answer that is no passkey answer raises: a part missing, a value of the wrong kind, bytes too
# short, a number out of range, nesting past a reader. Never MemoryError: after these checks nothing asks for memory
# an answer names, and if something did it must show, not be refused as a wrong passkey.
UNREADABLE: Final = (
    LookupError,
    TypeError,
    ValueError,
    AttributeError,
    struct.error,
    RecursionError,
    OverflowError,
)


class KeyRefusedError(ValueError):
    """A new passkey whose key the rules refuse: a kind the registration did not offer, an RSA key of a size no passkey
    has, a key that checks no signature."""


# The longest answer that is parsed at all, in characters of the posted JSON. A browser's built-in authenticator sends
# about 760 characters when a passkey is added and 630 when one is used; a security key that adds its attestation
# certificates sends 1 to 4 KB. The cap bounds the JSON parser (JSON nested deep enough to stop Python's parser takes
# about 20 KB) and the size of everything below; what a number in the answer stands for is the shape checks' job.
PASSKEY_ANSWER_MAX: Final = 16 * 1024
# CBOR levels in an answer. A browser's: the attestation object 3 (its map, the statement's map, the certificates'
# list), a key 1, extension outputs 2.
NESTING_MAX: Final = 8
# An RSA key's size in bits: 2048 is today's least; 8192 is more than any authenticator makes and bounds the cost of
# checking with it.
RSA_BITS: Final = (2048, 8192)
# The algorithms fido2 checks as RSA, and COSE's key type RSA (member 1).
RSA_ALGORITHMS: Final = frozenset({RS256.ALGORITHM, PS256.ALGORITHM, RS1.ALGORITHM})
RSA_KIND: Final = 3
# The authenticator data's flags "a key follows" and "extensions follow", and its length before them (the site's hash,
# the flags, the counter).
FLAG_KEY: Final = 0x40
FLAG_EXTENSIONS: Final = 0x80
HEADER: Final = 37


def answer_json(raw: str, where: str) -> Any:
    """The posted answer as JSON. ValueError when it is over the cap (then nothing parses it), is no JSON, or nests
    deeper than the parser goes. ``where``: the form it was posted to, for the log."""
    if len(raw) > PASSKEY_ANSWER_MAX:
        logger.warning(
            "A passkey answer of %d characters (at most %d are read) on %s: refused",
            len(raw),
            PASSKEY_ANSWER_MAX,
            where,
        )
        msg = "longer than a passkey answer"
        raise ValueError(msg)
    try:
        return json.loads(raw)
    except RecursionError:
        logger.warning("A passkey answer nested deeper than the parser goes on %s: refused", where)
        msg = "nested deeper than the parser goes"
        raise ValueError(msg) from None


def _bytes_of(value: Any, what: str) -> bytes:
    """The bytes of a value that must be base64url TEXT (a number here is what fido2 turns into that many bytes)."""
    if not isinstance(value, str):
        msg = f"{what} is no text"
        raise TypeError(msg)
    text = value.encode("ascii")
    return base64.urlsafe_b64decode(text + b"=" * (-len(text) % 4))


def _object(value: Any, what: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        msg = f"{what} is no object"
        raise TypeError(msg)
    return value


def _client_data(response: dict[str, Any]) -> None:
    """The client data: JSON in base64url text, an object whose type, origin and challenge are text."""
    data = _object(json.loads(_bytes_of(response.get("clientDataJSON"), "clientDataJSON")), "the client data")
    for name in ("type", "origin", "challenge"):
        if not isinstance(data.get(name), str):
            msg = f"the client data's {name} is no text"
            raise TypeError(msg)


def _cbor_end(data: bytes, start: int) -> int:
    """Where the CBOR item at ``start`` ends. Walks it as fido2's reader does (numbers, bytes and text that may be cut
    short by the end, lists, maps, and kind 7 as a simple value) but in a loop that counts the levels: ValueError past
    NESTING_MAX, for a kind fido2 does not read, or when the bytes end where an item must stand."""
    open_items = [1]  # how many items each open level still expects
    at = start
    while open_items:
        if open_items[-1] == 0:
            open_items.pop()
            continue
        open_items[-1] -= 1
        if at >= len(data):
            msg = "CBOR ends where an item must stand"
            raise ValueError(msg)
        kind, more = data[at] >> 5, data[at] & 0b11111
        at += 1
        if kind == 7:
            continue
        if kind == 6:
            msg = "a CBOR tag"
            raise ValueError(msg)
        if more < 24:
            number = more
        elif more <= 27:
            size = 1 << (more - 24)
            if at + size > len(data):
                msg = "CBOR ends inside a number"
                raise ValueError(msg)
            number = int.from_bytes(data[at : at + size], "big")
            at += size
        else:
            msg = "a CBOR length fido2 does not read"
            raise ValueError(msg)
        if kind in (2, 3):  # bytes, text
            at = min(at + number, len(data))
        elif kind in (4, 5):  # a list, a map
            if len(open_items) > NESTING_MAX:
                msg = "CBOR nested deeper than a passkey answer goes"
                raise ValueError(msg)
            open_items.append(number * (kind - 3))
    return at


def _authenticator_data(data: bytes) -> None:
    """The CBOR inside the authenticator data (a new key, extension outputs) nests no deeper than NESTING_MAX. The rest
    of its shape is fido2's to read: what it can't read there is one of UNREADABLE."""
    if len(data) < HEADER:
        msg = "authenticator data too short"
        raise ValueError(msg)
    flags, at = data[32], HEADER
    if flags & FLAG_KEY:
        at += 16 + 2 + int.from_bytes(data[at + 16 : at + 18], "big")  # the AAGUID, the id's length, the id
        at = _cbor_end(data, at)
    if flags & FLAG_EXTENSIONS:
        _cbor_end(data, at)


def _common(credential: Any) -> dict[str, Any]:
    """What both kinds of answer share. Returns its ``response``."""
    answer = _object(credential, "the answer")
    if not isinstance(answer.get("id"), str):  # (fido2 only compares it with rawId)
        msg = "id is no text"
        raise TypeError(msg)
    _bytes_of(answer.get("rawId"), "rawId")
    if answer.get("clientExtensionResults") is not None:
        _object(answer["clientExtensionResults"], "clientExtensionResults")
    response = _object(answer.get("response"), "response")
    _client_data(response)
    return response


def read_use(credential: Any) -> None:
    """The answer of a passkey that is used (sign-in, second factor, confirming): its shape, then fido2's own parse."""
    response = _common(credential)
    _authenticator_data(_bytes_of(response.get("authenticatorData"), "authenticatorData"))
    _bytes_of(response.get("signature"), "signature")
    if response.get("userHandle") is not None:
        _bytes_of(response["userHandle"], "userHandle")
    allauth_passkeys.parse_authentication_response(credential)


def _attestation(response: dict[str, Any]) -> None:
    """The attestation object: CBOR in base64url text, nested no deeper than NESTING_MAX, a map whose ``authData`` is
    bytes."""
    raw = _bytes_of(response.get("attestationObject"), "attestationObject")
    if _cbor_end(raw, 0) != len(raw):
        msg = "bytes after the attestation object"
        raise ValueError(msg)
    parts = cbor.decode(raw)
    if not isinstance(parts, dict) or not isinstance(parts.get("authData"), bytes):
        msg = "the attestation object's authData is no bytes"
        raise TypeError(msg)
    _authenticator_data(parts["authData"])


def checks_signatures(key: Any) -> None:
    """A key able to check a signature: asked to check an empty one, it must say "wrong" (InvalidSignature). One that
    can't (a kind fido2 does not know, a number where its bytes belong) raises one of UNREADABLE."""
    try:
        key.verify(b"", b"")  # (an empty signature is wrong for every key)
    except InvalidSignature:
        return
    except (NotImplementedError, UnsupportedAlgorithm):
        pass
    msg = "a key that checks no signature"
    raise ValueError(msg)


def _key_is_good(key: Any, algorithms: frozenset[int]) -> None:
    """A new passkey's key: of a kind the registration offered, an RSA key within RSA_BITS, able to check a signature.
    fido2 looks at none of this when no attestation is asked for."""
    if key.get(3) not in algorithms:
        msg = "a key of a kind the registration did not offer"
        raise KeyRefusedError(msg)
    # fido2 picks how to check by the algorithm (member 3), whatever key type member 1 names: the two must agree.
    used_as_rsa = key.get(3) in RSA_ALGORITHMS
    if used_as_rsa != (key.get(1) == RSA_KIND):
        msg = "a key whose type and algorithm do not agree on RSA"
        raise KeyRefusedError(msg)
    if used_as_rsa:
        modulus = int.from_bytes(key[-1], "big")
        if not RSA_BITS[0] <= modulus.bit_length() <= RSA_BITS[1] or modulus % 2 == 0:
            msg = "an RSA key of a size no passkey has"
            raise KeyRefusedError(msg)
    try:
        checks_signatures(key)
    except ValueError as exc:
        raise KeyRefusedError(str(exc)) from None


def registration(credential: Any) -> Any:
    """A registration answer read by its shape, then fido2's own parse (allauth's call): the parsed answer. For a passkey
    that is added and for one read again from the database."""
    _attestation(_common(credential))
    return allauth_passkeys.parse_registration_response(credential)


def _credential_data(registered: Any) -> Any:
    """A parsed registration's key and id, which must be there (fido2's own check only asserts it)."""
    data = registered.response.attestation_object.auth_data.credential_data
    if data is None:
        msg = "a registration answer without its key"
        raise ValueError(msg)
    return data


def stored(credential: Any) -> Any:
    """A stored passkey's registration: read by its shape, with its key there and able to check a signature. Raises one
    of UNREADABLE, or allauth's ValidationError, for a row that can't answer."""
    registered = registration(credential)
    checks_signatures(_credential_data(registered).public_key)
    return registered


def stored_key(credential: Any) -> Any:
    """A stored passkey's key and id (fido2's credential data)."""
    return _credential_data(stored(credential))


def offered_key_kinds() -> frozenset[int]:
    """The kinds of key the registration offers (COSE algorithm numbers, as fido2's server lists them)."""
    return frozenset(offered.alg for offered in allauth_passkeys.get_server().allowed_algorithms)


def read_new(credential: Any, algorithms: frozenset[int]) -> None:
    """The answer of a passkey that is added: its shape, fido2's own parse, and a key that is there and good.
    ``algorithms``: the kinds of key the registration offered."""
    _key_is_good(_credential_data(registration(credential)).public_key, algorithms)
