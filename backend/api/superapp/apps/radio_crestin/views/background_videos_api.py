from django.http import JsonResponse
from django.views import View

from ..services import background_videos

# The same list for every TV, changed rarely: an hour in every cache, so a video an editor turns off
# leaves the TVs within the hour, and a stale copy rather than an error while the API is down.
CACHE_CONTROL = 'public, max-age=3600, stale-while-revalidate=86400, stale-if-error=604800'
# An empty list is a minute's: kept an hour, one asked for between a deploy's migration and its
# seed hid the fireplace from every TV until the hour's address changed (2026-12-08).
EMPTY_CACHE_CONTROL = 'public, max-age=60'


class BackgroundVideoListView(View):
    """GET /api/v1/background-videos/ - the TV apps' looping background videos, enabled ones only."""

    def get(self, request):
        payload = background_videos.payload()
        response = JsonResponse(payload, json_dumps_params={'ensure_ascii': False})
        response['Cache-Control'] = CACHE_CONTROL if payload['videos'] else EMPTY_CACHE_CONTROL
        response['Access-Control-Allow-Origin'] = '*'
        return response
