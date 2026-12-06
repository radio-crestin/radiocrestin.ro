from django.http import JsonResponse
from django.views import View

from ..services import background_images

# The same list for every TV, changed rarely: a day in every cache, and a stale copy
# rather than an error while the API is down.
CACHE_CONTROL = 'public, max-age=86400, stale-while-revalidate=604800, stale-if-error=604800'


class BackgroundImageListView(View):
    """GET /api/v1/background-images/ - the TV apps' background pictures, enabled ones only."""

    def get(self, request):
        response = JsonResponse(background_images.payload(), json_dumps_params={'ensure_ascii': False})
        response['Cache-Control'] = CACHE_CONTROL
        response['Access-Control-Allow-Origin'] = '*'
        return response
