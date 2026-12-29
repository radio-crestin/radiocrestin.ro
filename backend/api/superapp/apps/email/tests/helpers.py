"""Shared test fixtures: in-memory attachment storage, Telnyx HTTP fakes, signed webhooks, an admin user."""
import base64
import json
import time
from unittest import mock

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from django.contrib.auth import get_user_model
from django.core.files.storage import InMemoryStorage
from django.utils import timezone

from superapp.apps.email.models import Mailbox

STORAGE = InMemoryStorage()
STORAGE_PATH = 'superapp.apps.email.tests.helpers.memory_storage'
PRIVATE_KEY = Ed25519PrivateKey.generate()
PUBLIC_KEY = base64.b64encode(PRIVATE_KEY.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()


def memory_storage():
    return STORAGE


def mailbox(**fields) -> Mailbox:
    """The only mailbox, and the default one (a project's migrations may have made others)."""
    Mailbox.objects.all().delete()
    values = {'email': 'contact@mail.example.org', 'name': 'Example', 'is_default': True,
              'telnyx_inbox_id': 'inbox-1', **fields}
    return Mailbox.objects.create(**values)


def admin_user(email='admin@example.org'):
    user = get_user_model().objects.create_superuser(email=email, password='x')
    if hasattr(user, 'email_verified'):  # a SuperApp user without a verified address has no permissions
        user.email_verified = timezone.now()
        user.save()
    return user


def signed(body: dict, at: float | None = None) -> tuple[bytes, dict]:
    raw = json.dumps(body).encode()
    timestamp = str(int(at or time.time()))
    signature = base64.b64encode(PRIVATE_KEY.sign(f'{timestamp}|'.encode() + raw)).decode()
    return raw, {'HTTP_TELNYX_SIGNATURE_ED25519': signature, 'HTTP_TELNYX_TIMESTAMP': timestamp}


class FakeResponse:
    def __init__(self, status=200, body=None, content=b''):
        self.status_code = status
        self._body = body
        self.content = json.dumps(body).encode() if body is not None else content
        self.text = self.content.decode('utf-8', 'replace')

    def json(self):
        return self._body

    def iter_content(self, size):
        for start in range(0, len(self.content), size):
            yield self.content[start:start + size]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def telnyx_api(responses: dict, base='https://api.telnyx.com/v2'):
    """Patches Telnyx's HTTP calls: `responses` maps 'METHOD path' (under `base`) or a content URL to a FakeResponse."""
    calls = []

    def request(method, url, **kwargs):
        key = f"{method} {url.removeprefix(base)}"
        calls.append((key, kwargs))
        return responses.get(key) or FakeResponse(404, {'errors': [{'detail': 'not found'}]})

    def get(url, **kwargs):
        calls.append((f'GET {url}', kwargs))
        return responses.get(url) or FakeResponse(404, content=b'')

    patches = mock.patch.multiple('superapp.apps.email.connectors.telnyx.requests', request=request, get=get)
    return patches, calls
