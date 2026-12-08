import base64
import binascii
import json
from datetime import datetime

from django.http import JsonResponse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt

from ..models import Stations
from ..services import audio_identification, audio_sync
from ..utils.streaming_pod_auth import is_streaming_pod

# ~60 s of Chromaprint items; a window is ~20 s.
MAX_ITEMS = 500


@method_decorator(csrf_exempt, name='dispatch')
class PodAudioSignatureView(View):
    """A streaming pod's audio fingerprint of a few seconds it published (services/audio_sync.py).

    POST /api/v1/pod-audio-signature/   (X-Streaming-Api-Key)
    Body: {station_slug, start: ISO time item 0 played (segment PDT), item_seconds, items: base64 of
           little-endian uint32 Chromaprint items, title_read_at: optional ISO time the pod read the
           current song's ICY title, before the station's delay offset, identify: optional true}
    Answer: {want: bool, matched: [song ids]}: whether to keep sending windows for the current song.
    With identify (services/audio_identification.py): {identify_in: seconds until the next
    identification window, song_id: the song heard or null}.
    """

    def post(self, request):
        if not is_streaming_pod(request):
            return JsonResponse({'error': 'Unauthorized'}, status=401)
        try:
            body = json.loads(request.body)
            start = datetime.fromisoformat(body['start'].replace('Z', '+00:00'))
            item_seconds = float(body['item_seconds'])
            items = audio_sync.items_of(base64.b64decode(body['items'], validate=True))
            slug = str(body['station_slug'])
            title_read_at = body.get('title_read_at')
            title_read_at = datetime.fromisoformat(title_read_at.replace('Z', '+00:00')) if title_read_at else None
        except (KeyError, TypeError, ValueError, AttributeError, binascii.Error, UnicodeDecodeError):
            return JsonResponse({'error': 'Expected station_slug, start, item_seconds and items'}, status=400)
        if start.tzinfo is None or (title_read_at and title_read_at.tzinfo is None) or not items or len(items) > MAX_ITEMS or not 0.05 < item_seconds < 0.5:
            return JsonResponse({'error': 'Bad window'}, status=400)
        station_id = Stations.objects.filter(slug=slug).values_list('id', flat=True).first()
        if station_id is None:
            return JsonResponse({'error': 'Station not found'}, status=404)
        if body.get('identify') is True:
            return JsonResponse(audio_identification.upsert(station_id, start, items, item_seconds, timezone.now()))
        return JsonResponse(audio_sync.upsert(station_id, start, items, item_seconds, title_read_at))
