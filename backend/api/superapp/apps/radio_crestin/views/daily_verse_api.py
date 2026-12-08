from django.http import JsonResponse
from django.utils import timezone
from django.views import View

from ..services import daily_verse

MIN_MAX_AGE = 60
# A stale verse rather than an error while the API is down.
STALE_IF_ERROR = 86400


def cache_control(seconds_left: float) -> str:
    """Cached by everyone until the answer's `valid_until`: midnight in Romania, or soon for a stand-in."""
    max_age = max(MIN_MAX_AGE, int(seconds_left))
    return f'public, max-age={max_age}, stale-if-error={STALE_IF_ERROR}'


class DailyVerseView(View):
    """GET /api/v1/daily-verse/ - today's verse ("Versetul zilei") for the TV apps.

    Clients may add `?timestamp=<day>` to step past caches; it is ignored here.
    """

    def get(self, request):
        now = timezone.now()
        body, until = daily_verse.answer(now)
        response = JsonResponse(body, json_dumps_params={'ensure_ascii': False})
        response['Cache-Control'] = cache_control(daily_verse.seconds_between(now, until))
        response['Access-Control-Allow-Origin'] = '*'
        # The site-wide page cache keys on the URL and keeps a page up to a minute, with its
        # max-age as it was: just before midnight it would hand out yesterday's verse, and
        # later a max-age reaching past midnight. The answer is two small queries; the CDN caches it.
        response._skip_page_cache = True
        return response
