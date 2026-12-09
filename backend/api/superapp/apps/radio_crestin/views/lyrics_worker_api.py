"""The lyrics worker's API (backend/lyrics_worker/ is its client). Every call but the file one
needs X-Lyrics-Worker-Key.

POST /api/v1/lyrics-worker/claim/                {"worker", "limit"} -> {"songs": [task, ...]}
POST /api/v1/lyrics-worker/songs/<id>/upload/    {"worker", "kind": "audio"|"cover", "video_id", "extension"}
                                                 -> {"name", "url", "method", "headers"}
POST /api/v1/lyrics-worker/songs/<id>/recorded/  {"worker", "video_id"} -> {"song_id": the other song whose
                                                 recording that upload is, or null}
POST /api/v1/lyrics-worker/songs/<id>/result/    {"worker", "status", ...} -> {"ok": true}
PUT|GET /api/v1/lyrics-worker/files/<token>/     local storage only: the signed upload/download URL

The task and result shapes: services/song_recordings.py (`worker_task`, `upsert`).
"""
import json
import logging

from django.core import signing
from django.http import FileResponse, HttpResponse, JsonResponse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt

from ..models import RecordingStatus, SongRecording
from ..services import song_recordings, worker_files
from ..utils.lyrics_worker_auth import is_lyrics_worker

logger = logging.getLogger(__name__)

MAX_CLAIM = 50
# A recording's audio is a few MB; anything this large is not one.
MAX_LOCAL_UPLOAD_BYTES = 200 * 1024 * 1024


def _body(request) -> dict:
    try:
        body = json.loads(request.body or b'{}')
    except (json.JSONDecodeError, UnicodeDecodeError):
        return {}
    return body if isinstance(body, dict) else {}


def _worker(body: dict) -> str:
    return str(body.get('worker') or '').strip()[:64]


@method_decorator(csrf_exempt, name='dispatch')
class LyricsWorkerView(View):
    def dispatch(self, request, *args, **kwargs):
        if not is_lyrics_worker(request):
            return JsonResponse({'error': 'Unauthorized'}, status=401)
        return super().dispatch(request, *args, **kwargs)


class LyricsWorkerClaimView(LyricsWorkerView):
    def post(self, request):
        body = _body(request)
        worker = _worker(body)
        if not worker:
            return JsonResponse({'error': 'worker required'}, status=400)
        try:
            limit = max(1, min(MAX_CLAIM, int(body.get('limit', 1))))
        except (TypeError, ValueError):
            return JsonResponse({'error': 'limit must be a number'}, status=400)
        recordings = song_recordings.claim(worker, limit)
        categories = song_recordings.worker_categories() if recordings else []
        tasks = [song_recordings.worker_task(
            recording, worker_files.download_url(request, 'private', recording.audio.name), categories)
            for recording in recordings]
        return JsonResponse({'songs': tasks}, json_dumps_params={'ensure_ascii': False})


def _held(song_id: int, worker: str):
    return SongRecording.objects.filter(song_id=song_id, leased_by=worker, status=RecordingStatus.PROCESSING) \
        .select_related('song').first()


class LyricsWorkerUploadView(LyricsWorkerView):
    def post(self, request, song_id):
        body = _body(request)
        recording = _held(song_id, _worker(body))
        if recording is None:
            return JsonResponse({'error': 'not your song'}, status=409)
        kind = body.get('kind')
        if kind not in ('audio', 'cover'):
            return JsonResponse({'error': 'kind must be audio or cover'}, status=400)
        name = song_recordings.upload_name(recording.song, kind, str(body.get('video_id') or ''),
                                           str(body.get('extension') or ''))
        storage_kind = 'private' if kind == 'audio' else 'public'
        return JsonResponse({'name': name, **worker_files.upload_target(request, storage_kind, name)})


class LyricsWorkerRecordedView(LyricsWorkerView):
    """Whether another song already has this upload as its recording: the worker's song is then a
    duplicate, sent back as such without being downloaded or transcribed."""

    def post(self, request, song_id):
        body = _body(request)
        if _held(song_id, _worker(body)) is None:
            return JsonResponse({'error': 'not your song'}, status=409)
        return JsonResponse({'song_id': song_recordings.recorded_by(str(body.get('video_id') or ''), song_id)})


class LyricsWorkerResultView(LyricsWorkerView):
    def post(self, request, song_id):
        body = _body(request)
        try:
            recording = song_recordings.upsert(song_id, _worker(body), body)
        except song_recordings.ResultRefused as error:
            logger.warning('Lyrics worker result refused for song %s: %s', song_id, error)
            return JsonResponse({'error': str(error)}, status=409)
        return JsonResponse({'ok': True, 'status': recording.status})


@method_decorator(csrf_exempt, name='dispatch')
class LyricsWorkerFileView(View):
    """Local storage only: the token itself is the permission (signed, one hour)."""

    def _file(self, token):
        try:
            return worker_files.signed_file(token)
        except signing.BadSignature:
            return None

    def put(self, request, token):
        found = self._file(token)
        if found is None:
            return JsonResponse({'error': 'Bad or expired link'}, status=403)
        if len(request.body) > MAX_LOCAL_UPLOAD_BYTES:
            return JsonResponse({'error': 'Too large'}, status=413)
        worker_files.save_local(*found, request.body)
        return HttpResponse(status=200)

    def get(self, request, token):
        found = self._file(token)
        if found is None or not found[0].exists(found[1]):
            return JsonResponse({'error': 'Not found'}, status=404)
        storage, name = found
        return FileResponse(storage.open(name, 'rb'), content_type=worker_files.content_type(name))
