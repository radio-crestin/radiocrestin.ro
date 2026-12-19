import re

from django.http import JsonResponse
from django.views import View

from ..services import background_images

# The same list for every TV, changed rarely: a day in every cache, and a stale copy
# rather than an error while the API is down. Never past the season's last day (`max_age`).
CACHE_CONTROL = 'public, max-age={max_age}, stale-while-revalidate=604800, stale-if-error=604800'
CACHE_SECONDS = 86400
# A batch of the season's pictures: its order changes every hour.
BATCH_CACHE_CONTROL = 'public, max-age={max_age}, stale-if-error=86400'
BATCH_CACHE_SECONDS = 3600
BATCH_PARAMS = {'season', 'batch'}
SEED = re.compile(r'\d{1,12}')


class BackgroundImageListView(View):
    """GET /api/v1/background-images/ - the TV apps' background pictures, enabled ones only.

    Without `season` or `batch` (the apps already in the stores, which send only `?timestamp=<day>` or
    nothing): today's season's pictures, all in one list. With `season` (`current` or
    winter/spring/summer/autumn) or `batch` (0, 1, 2...): up to 50 pictures of the season, then the next 50
    with `batch=<next_batch>&seed=<seed>` of the answer (services/background_images.py).
    """

    def get(self, request):
        if BATCH_PARAMS & request.GET.keys():
            body = background_images.batch_payload(
                season=season_asked(request.GET.get('season')),
                batch=batch_asked(request.GET.get('batch')),
                seed=seed_asked(request.GET.get('seed')),
            )
            cache_control, seconds = BATCH_CACHE_CONTROL, BATCH_CACHE_SECONDS
        else:
            body = background_images.payload()
            cache_control, seconds = CACHE_CONTROL, CACHE_SECONDS
        response = JsonResponse(body, json_dumps_params={'ensure_ascii': False})
        response['Cache-Control'] = cache_control.format(max_age=max_age(seconds))
        response['Access-Control-Allow-Origin'] = '*'
        return response


def max_age(seconds: int) -> int:
    """`seconds`, or fewer to end with the season: the address of a list (a day's or an hour's) does not
    name the season, so a copy kept past its last day would show the season gone."""
    return min(seconds, background_images.seconds_left_in_season())


def season_asked(value: str | None) -> str:
    """The season named, or today's for `current`, a missing or an unknown one."""
    seasons = {season.value for season in background_images.SEASONS}
    return value if value in seasons else background_images.current_season()


def batch_asked(value: str | None) -> int:
    return int(value) if value and value.isdigit() else 0


def seed_asked(value: str | None) -> str:
    """The seed an app sends back with the next batches; the current hour's when it sends none."""
    return value if value and SEED.fullmatch(value) else background_images.hour_seed()
