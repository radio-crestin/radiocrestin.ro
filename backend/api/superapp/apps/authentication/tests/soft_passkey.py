"""A software passkey (an EC P-256 key) that answers allauth's pages as a browser's authenticator would, and helpers
that build answers no browser makes."""

import base64
import hashlib
import json
import os
import re
import struct

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fido2 import cbor
from fido2.cose import ES256, RS256

ORIGIN = "https://testserver"
FLAG_UP, FLAG_UV, FLAG_KEY, FLAG_EXTENSIONS = 0x01, 0x04, 0x40, 0x80


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def js_data(page) -> dict:
    """The options the page hands the browser (``{{ js_data|json_script:"js_data" }}``)."""
    found = re.search(rb'<script id="js_data" type="application/json">(.*?)</script>', page.content, re.S)
    assert found is not None, page.content[:500]
    return json.loads(found.group(1))


def _client_data(kind: str, challenge: str) -> bytes:
    return json.dumps({"type": kind, "challenge": challenge, "origin": ORIGIN}).encode()


class SoftPasskey:
    def __init__(self, cose_key: dict | None = None, private_key=None):
        self.private_key = private_key or ec.generate_private_key(ec.SECP256R1())
        self.cose_key = cose_key or dict(ES256.from_cryptography_key(self.private_key.public_key()))
        self.credential_id = os.urandom(16)
        self.counter = 0

    @classmethod
    def rsa(cls, bits: int):
        private = rsa.generate_private_key(public_exponent=65537, key_size=bits)
        return cls(cose_key=dict(RS256.from_cryptography_key(private.public_key())), private_key=private)

    def _rp_hash(self, rp_id: str) -> bytes:
        return hashlib.sha256(rp_id.encode()).digest()

    def register(self, options: dict) -> dict:
        """The answer to ``creation_options`` (as the add page hands them over)."""
        public = options["creation_options"]["publicKey"]
        auth_data = (
            self._rp_hash(public["rp"]["id"])
            + struct.pack(">BI", FLAG_UP | FLAG_UV | FLAG_KEY, self.counter)
            + bytes(16)
            + struct.pack(">H", len(self.credential_id))
            + self.credential_id
            + cbor.encode(self.cose_key)
        )
        attestation = cbor.encode({"fmt": "none", "attStmt": {}, "authData": auth_data})
        return {
            "id": b64(self.credential_id),
            "rawId": b64(self.credential_id),
            "type": "public-key",
            "authenticatorAttachment": "platform",
            "response": {
                "clientDataJSON": b64(_client_data("webauthn.create", public["challenge"])),
                "attestationObject": b64(attestation),
                "transports": ["internal"],
            },
            "clientExtensionResults": {"credProps": {"rk": True}},
        }

    def use(self, options: dict, user_handle: bytes | None = None) -> dict:
        """The answer to ``request_options`` (the second factor's or the confirmation's page)."""
        public = options["request_options"]["publicKey"]
        self.counter += 1
        auth_data = self._rp_hash(public["rpId"]) + struct.pack(">BI", FLAG_UP | FLAG_UV, self.counter)
        client_data = _client_data("webauthn.get", public["challenge"])
        signed = auth_data + hashlib.sha256(client_data).digest()
        if isinstance(self.private_key, rsa.RSAPrivateKey):
            from cryptography.hazmat.primitives.asymmetric import padding

            signature = self.private_key.sign(signed, padding.PKCS1v15(), hashes.SHA256())
        else:
            signature = self.private_key.sign(signed, ec.ECDSA(hashes.SHA256()))
        response = {
            "clientDataJSON": b64(client_data),
            "authenticatorData": b64(auth_data),
            "signature": b64(signature),
        }
        if user_handle is not None:
            response["userHandle"] = b64(user_handle)
        return {
            "id": b64(self.credential_id),
            "rawId": b64(self.credential_id),
            "type": "public-key",
            "response": response,
            "clientExtensionResults": {},
        }


def used_answer(*, extensions: bytes = b"", signature=None, client_data=None) -> dict:
    """The answer of a passkey that is used, of the right shape but for the parts given: authenticator data with
    "extensions follow" and then ``extensions``; ``signature`` or ``client_data`` in their places."""
    auth_data = bytes(32) + bytes([FLAG_UP | (FLAG_EXTENSIONS if extensions else 0)]) + struct.pack(">I", 1)
    key = b64(b"k" * 16)
    return {
        "id": key,
        "rawId": key,
        "type": "public-key",
        "response": {
            "clientDataJSON": b64(_client_data("webauthn.get", b64(b"c" * 32))) if client_data is None else client_data,
            "authenticatorData": b64(auth_data + extensions),
            "signature": b64(b"s" * 64) if signature is None else signature,
        },
        "clientExtensionResults": {},
    }
