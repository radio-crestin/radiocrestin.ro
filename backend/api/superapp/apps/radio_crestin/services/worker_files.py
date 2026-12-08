"""Where the lyrics worker uploads a recording's files and downloads them again.

With S3 storage (production) the worker gets presigned URLs and talks to the bucket directly: the
backend never carries the audio, and the worker holds no storage keys. Audio goes to the private
bucket, covers to the public one. With local storage (development) the URLs point at the backend
itself (views/lyrics_worker_api.py, LyricsWorkerFileView), signed the same way.
"""
from django.core import signing
from django.core.files.base import ContentFile
from django.urls import reverse
from storages.backends.s3 import S3Storage

from ...storage.config import get_private_storage, get_public_storage

URL_SECONDS = 3600
SIGNING_SALT = 'lyrics-worker-file'
STORAGES = {'private': get_private_storage, 'public': get_public_storage}
CONTENT_TYPES = {
    'opus': 'audio/ogg', 'ogg': 'audio/ogg', 'webm': 'audio/webm', 'm4a': 'audio/mp4', 'mp3': 'audio/mpeg',
    'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'png': 'image/png', 'webp': 'image/webp',
}


def content_type(name: str) -> str:
    return CONTENT_TYPES.get(name.rsplit('.', 1)[-1].lower(), 'application/octet-stream')


def _local_url(request, storage_kind: str, name: str) -> str:
    token = signing.dumps({'storage': storage_kind, 'name': name}, salt=SIGNING_SALT)
    return request.build_absolute_uri(reverse('api_v1_lyrics_worker_file', args=[token]))


def upload_target(request, storage_kind: str, name: str) -> dict:
    """`{"url", "method": "PUT", "headers"}`: send the file's bytes there."""
    storage = STORAGES[storage_kind]()
    headers = {'Content-Type': content_type(name)}
    if not isinstance(storage, S3Storage):
        return {'url': _local_url(request, storage_kind, name), 'method': 'PUT', 'headers': headers}
    params = {'Bucket': storage.bucket_name, 'Key': storage._normalize_name(name), 'ContentType': headers['Content-Type']}
    if storage.default_acl:
        params['ACL'] = headers['x-amz-acl'] = storage.default_acl
    url = storage.connection.meta.client.generate_presigned_url('put_object', Params=params, ExpiresIn=URL_SECONDS)
    return {'url': url, 'method': 'PUT', 'headers': headers}


def download_url(request, storage_kind: str, name: str) -> str:
    """A URL the worker can GET the file from for the next hour; '' without a file."""
    if not name:
        return ''
    storage = STORAGES[storage_kind]()
    if not isinstance(storage, S3Storage):
        return _local_url(request, storage_kind, name)
    return storage.url(name, expire=URL_SECONDS)


def signed_file(token: str) -> tuple:
    """(storage, name) of a local URL's token; signing.BadSignature when it is not ours or expired."""
    data = signing.loads(token, salt=SIGNING_SALT, max_age=URL_SECONDS)
    return STORAGES[data['storage']](), data['name']


def save_local(storage, name: str, data: bytes) -> None:
    """Writes the file under exactly `name`, replacing an earlier upload."""
    if storage.exists(name):
        storage.delete(name)
    storage.save(name, ContentFile(data))
