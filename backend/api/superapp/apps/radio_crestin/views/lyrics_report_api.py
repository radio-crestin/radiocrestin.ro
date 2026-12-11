import json

from django.http import JsonResponse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt

from ..models import LyricsReport, LyricsReportReason, Songs, Stations
from ..services import lyrics_reports
from ..utils.client_request import client_ip, safe_ip
from ..utils.rate_limits import over_limit

# A report is ~200 bytes.
MAX_BODY_BYTES = 4 * 1024
MAX_DEVICE_ID_LENGTH = LyricsReport._meta.get_field('device_id').max_length
MAX_MESSAGE_LENGTH = LyricsReport._meta.get_field('message').max_length
# Generous per IP, as the reviews (many phones share a carrier's address); a listener reports a
# few songs an evening, and a second report of a song only replaces the first.
RATE_PER_IP = '30/h'
RATE_PER_DEVICE = '20/h'


def _json(data, status):
    response = JsonResponse(data, status=status)
    response['Cache-Control'] = 'private, no-store'
    response['Access-Control-Allow-Origin'] = '*'
    return response


def _text(value, max_length):
    return value.strip()[:max_length] if isinstance(value, str) else ''


@method_decorator(csrf_exempt, name='dispatch')
class LyricsReportView(View):
    """POST /api/v1/songs/<id>/lyrics/report/ - the listener says the song's lyrics are wrong.

    Body (JSON): {"reason": "other_song" | "out_of_sync" | "typos" | "other", "device_id": str,
    "station_id": int?, "message": str?, "platform": str?, "app_version": str?}
    201 {"status": "ok", "created": true}, or 200 with "created": false when it replaced the device's
    report of the song; 400 {"error": ...} for a bad body, 404 for an unknown song, 413 above
    MAX_BODY_BYTES, 429 when rate limited.
    """

    def post(self, request, song_id):
        ip = safe_ip(client_ip(request))
        if over_limit(request, 'lyrics-report-ip', ip, RATE_PER_IP):
            return _json({'error': 'rate limited'}, 429)
        try:
            length = int(request.META.get('CONTENT_LENGTH') or 0)
        except ValueError:
            length = 0
        if length > MAX_BODY_BYTES or len(request.body) > MAX_BODY_BYTES:
            return _json({'error': 'payload too large'}, 413)
        try:
            data = json.loads(request.body or b'{}')
        except (ValueError, UnicodeDecodeError):
            return _json({'error': 'invalid json'}, 400)
        if not isinstance(data, dict):
            return _json({'error': 'expected a json object'}, 400)

        reason = data.get('reason')
        if reason not in LyricsReportReason.values:
            return _json({'error': 'reason is invalid'}, 400)
        device_id = data.get('device_id')
        if not isinstance(device_id, str) or not device_id.strip():
            return _json({'error': 'device_id is required'}, 400)
        device_id = device_id.strip()
        if len(device_id) > MAX_DEVICE_ID_LENGTH:
            return _json({'error': 'device_id is too long'}, 400)
        message = data.get('message') or ''
        if not isinstance(message, str) or len(message.strip()) > MAX_MESSAGE_LENGTH:
            return _json({'error': 'message is invalid'}, 400)
        station_id = data.get('station_id')
        if station_id is not None and (isinstance(station_id, bool) or not isinstance(station_id, int)):
            return _json({'error': 'station_id is invalid'}, 400)
        if over_limit(request, 'lyrics-report-device', device_id, RATE_PER_DEVICE):
            return _json({'error': 'rate limited'}, 429)

        song = Songs.objects.filter(id=song_id).only('id').first()
        if song is None:
            return _json({'error': 'Song not found'}, 404)
        # A station gone since is no reason to lose the report.
        station = Stations.objects.filter(id=station_id).only('id').first() if station_id else None

        _report, created = lyrics_reports.upsert(
            song, device_id,
            station=station,
            reason=reason,
            message=message.strip(),
            platform=_text(data.get('platform'), 32),
            app_version=_text(data.get('app_version'), 32),
            ip=ip,
        )
        return _json({'status': 'ok', 'created': created}, 201 if created else 200)

    def options(self, request, *args, **kwargs):
        response = _json({}, 200)
        response['Access-Control-Allow-Methods'] = 'POST, OPTIONS'
        response['Access-Control-Allow-Headers'] = 'Content-Type'
        response['Access-Control-Max-Age'] = '86400'
        return response
