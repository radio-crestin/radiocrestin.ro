from django.http import JsonResponse
from django.views import View

from ..models import Songs
from ..services import song_lyrics, song_recordings, song_variants

# Lyrics rarely change: an hour in every cache (an edit in the admin shows within it), and a
# stale copy rather than an error while the API is down.
CACHE_CONTROL = 'public, max-age=3600, stale-while-revalidate=86400, stale-if-error=86400'


class SongLyricsView(View):
    """GET /api/v1/songs/<id>/lyrics/ - a song's lyrics for the apps' lyrics screen.

    `{"id", "lyrics": str|null, "synced": [{"time": seconds, "text": str}]|null,
    "source": "manual"|"resurse_crestine"|"ai"|"youtube"|"lrclib"|null, "sections": [{"kind", "first", "last"}]|null,
    "synced_to_recording": bool, "youtube_url": str|null}` (services/song_lyrics.py `payload` says what the parts
    count; youtube_url: the song's own recording on YouTube, song_recordings.youtube_url).
    The now-playing payloads say which songs have any (`song.has_lyrics`).
    """

    def get(self, request, song_id):
        song = Songs.objects.filter(id=song_variants.current_id(song_id)).select_related('recording').only(
            'id', 'lyrics', 'synced_lyrics', 'lyrics_source', 'synced_lyrics_on_recording', 'lyrics_sections',
            'youtube_url', 'recording__id', 'recording__status', 'recording__youtube_video_id').first()
        if song is None:
            response = JsonResponse({'error': 'Song not found'}, status=404)
        else:
            body = {**song_lyrics.payload(song), 'youtube_url': song_recordings.youtube_url(song)}
            response = JsonResponse(body, json_dumps_params={'ensure_ascii': False})
        response['Cache-Control'] = CACHE_CONTROL
        response['Access-Control-Allow-Origin'] = '*'
        return response
