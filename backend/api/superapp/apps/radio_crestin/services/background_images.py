"""The TV apps' background pictures, as /api/v1/background-images/ serves them.

Every app gets the pictures of a season: its pool, the season's own pictures and the "any season" ones, topped
up from other seasons when it has too few by day or by night (`season_pool`). Two forms of the list:

- `payload()`: today's pool whole, for the apps already in the stores (they ask without `season` or `batch`).
- `batch_payload()`: newer apps ask for a season's pool BATCH_SIZE at a time. Its night pictures and its other
  ones (day or any hour) are shuffled apart, in an order seeded by the hour, and every batch takes the next
  slice of each: a batch always brings night pictures (the apps pick by whether it is dark outside),
  consecutive batches never share a picture once the pool has 2 x BATCH_SIZE, and `next_batch` returns to 0
  once the batches have walked the whole pool, the borrowed pictures included.
  The apps send the `seed` they got back with the next batches, so a walk that spans hours keeps one order.
"""
import math
import random
import re
from datetime import datetime
from urllib.parse import urlencode, urlsplit
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.utils import timezone

from ..models import BackgroundImage, Season
from . import content_categories
from .picture_copies import shown_url

UNSPLASH_HOST = 'images.unsplash.com'
BATCH_SIZE = 50
# Night pictures in every batch when the pool has that many: the apps show only those after dusk.
NIGHT_FLOOR = 15
POOL_CACHE_SECONDS = 3600
POOL_CACHE_KEY = 'background-images:pool:v2:{season}'
ROMANIA = ZoneInfo('Europe/Bucharest')
SEASONS = (Season.WINTER, Season.SPRING, Season.SUMMER, Season.AUTUMN)
# Pictures a season's pool has by day, and by night, before others stand in. The apps show only the day ones or
# only the night ones, a new one every minute by default: 60 of each is an hour without a repeat.
PICTURES_FLOOR = 60
# What a description shows that only some seasons have, and those seasons. A picture of another season stands in
# only for a season all its words allow; one without any of them is season-neutral (a sky, a lake, a mountain).
SCENE_WORDS = (
    (re.compile(r'snow|frost|\bic[ey]\b|frozen|winter|christmas'), {'winter'}),
    (re.compile(r'blossom|bloom|tulip|cherr|orchard|lilac|rapeseed|easter|\bspring\b'), {'spring'}),
    (re.compile(r'beach|\bsand|sunflower|lavender|summer|firefl|sailboat|turquoise'), {'summer'}),
    (re.compile(r'autumn|foliage|larch|aspen|maple|orange-leaved'), {'autumn'}),
    (re.compile(r'green|lush|meadow|flower|popp(?:y|ies)|clover|fireweed|pasture|grass'), {'spring', 'summer'}),
    (re.compile(r'wheat|\bhay\b|harvest|golden field'), {'summer', 'autumn'}),
    (re.compile(r'\bbare\b'), {'autumn', 'winter'}),
)
# The feasts: a Christmas picture only in winter, an Easter one only in spring.
CATEGORY_SEASONS = {'craciun': {'winter'}, 'pasti': {'spring'}}
SEASON_OF_MONTH = {
    12: Season.WINTER, 1: Season.WINTER, 2: Season.WINTER,
    3: Season.SPRING, 4: Season.SPRING, 5: Season.SPRING,
    6: Season.SUMMER, 7: Season.SUMMER, 8: Season.SUMMER,
    9: Season.AUTUMN, 10: Season.AUTUMN, 11: Season.AUTUMN,
}


def sized_url(image_url: str, width: int) -> str:
    """An Unsplash picture at `width` pixels (Unsplash resizes on request); other URLs as they are."""
    if urlsplit(image_url).hostname != UNSPLASH_HOST:
        return image_url
    base = image_url.split('?', 1)[0]
    return f"{base}?{urlencode({'w': width, 'q': 80, 'fm': 'jpg', 'fit': 'crop'})}"


def season_of(moment: datetime) -> str:
    """The season of a date in Romania: winter from December to February, spring from March, and so on."""
    return SEASON_OF_MONTH[moment.astimezone(ROMANIA).month].value


def current_season(now: datetime | None = None) -> str:
    return season_of(now or timezone.now())


def seconds_left_in_season(now: datetime | None = None) -> int:
    """Until midnight in Romania on the first day of the next season (1 March, 1 June, 1 September,
    1 December): a cache must not keep a season's list past it."""
    now = now or timezone.now()
    local = now.astimezone(ROMANIA)
    next_first_month = local.month // 3 * 3 + 3  # 15 is March of the next year
    year = local.year + next_first_month // 13
    starts = datetime(year, (next_first_month - 1) % 12 + 1, 1, tzinfo=ROMANIA)
    return math.ceil(starts.timestamp() - now.timestamp())


def hour_seed(now: datetime | None = None) -> str:
    """The hour in Romania as YYYYMMDDHH: the order of the pictures changes with it."""
    return (now or timezone.now()).astimezone(ROMANIA).strftime('%Y%m%d%H')


def _picture(image: BackgroundImage) -> dict:
    return {
        'id': image.id,
        'url': shown_url(image.image_url, image.copy_url),
        'description': image.description,
        'photographer': image.photographer,
        'source_url': image.source_url,
        'time_of_day': image.time_of_day,
        'season': image.season,
        'categories': content_categories.slugs(image),
    }


def _enabled():
    return BackgroundImage.objects.filter(enabled=True).order_by('id').prefetch_related(
        content_categories.prefetch(),
    )


def payload() -> dict:
    """Today's pool, in admin order; the apps shuffle it and pick day or night themselves.

    The apps already in the stores ask for this list and decode only `images` (id, url, description,
    photographer, time_of_day): they got every season's pictures until the pool was given to them too.
    `categories` (slugs) came later: the apps show the pictures sharing one with the song heard more often,
    and older apps ignore it. So do they `season`.
    """
    return {'images': season_pool(current_season())}


def season_pool(season: str) -> list[dict]:
    """The enabled pictures of `season` and of any season, in admin order, topped up by `filled`; kept an hour
    in the cache."""
    key = POOL_CACHE_KEY.format(season=season)
    pool = cache.get(key)
    if pool is None:
        pool = filled([_picture(image) for image in _enabled()], season)
        cache.set(key, pool, POOL_CACHE_SECONDS)
    return pool


def filled(pictures: list[dict], season: str) -> list[dict]:
    """The pictures of `season` and of any season, then, while it has fewer than PICTURES_FLOOR to show by
    night or by day, the best fitting pictures of other seasons for that time of day.

    The best fitting, from the descriptions and categories (SCENE_WORDS, CATEGORY_SEASONS) and the order of
    the year: first those whose scene names the season's look too (bare trees in winter, meadows and wheat in
    summer), then season-neutral scenes (stars, moon, lakes, mountains, fog), from a neighbouring season before
    the opposite one (their colours still show the season they were taken in), then in admin order (the first,
    hand-picked pictures before those added with the seasons). Never one whose scene belongs to other seasons only: snow, ice, Christmas
    out of winter; blossoms, Easter out of spring; beaches, sunflowers, lavender out of summer; autumn leaves
    out of autumn; green meadows in autumn or winter.
    """
    pool = [picture for picture in pictures if picture['season'] in (season, Season.ANY)]
    taken = {picture['id'] for picture in pool}
    stand_ins = sorted(
        (picture for picture in pictures if picture['id'] not in taken and season in scene_seasons(picture)),
        key=lambda picture: fit_rank(picture, season),
    )
    for time_of_day in ('night', 'day'):
        missing = PICTURES_FLOOR - sum(shows_at(picture, time_of_day) for picture in pool)
        if missing <= 0:
            continue
        extra = [picture for picture in stand_ins
                 if picture['id'] not in taken and shows_at(picture, time_of_day)][:missing]
        pool += extra
        taken.update(picture['id'] for picture in extra)
    return pool


def shows_at(picture: dict, time_of_day: str) -> bool:
    """Whether the apps show the picture at that time of day: the night ones only at night, the day ones by
    day, those for any hour at both."""
    return picture['time_of_day'] in (time_of_day, 'any')


def scene_seasons(picture: dict) -> set[str]:
    """The seasons a picture's scene suits: those all its words and categories allow; when these disagree
    with each other or with the picture's own season, only its own."""
    seasons = set(SEASONS)
    description = picture['description'].lower()
    for words, allowed in SCENE_WORDS:
        if words.search(description):
            seasons &= allowed
    for slug in picture['categories']:
        seasons &= CATEGORY_SEASONS.get(slug, seasons)
    return seasons if picture['season'] in seasons else {picture['season']}


def fit_rank(picture: dict, season: str) -> tuple:
    """How well a picture of another season stands in for `season` (see `filled`): lowest first."""
    neutral = len(scene_seasons(picture)) == len(SEASONS)
    return neutral, seasons_apart(picture['season'], season), picture['id']


def seasons_apart(first: str, second: str) -> int:
    """1 for neighbouring seasons, 2 for opposite ones."""
    steps = abs(SEASONS.index(first) - SEASONS.index(second))
    return min(steps, len(SEASONS) - steps)


def batch_shares(nights: int, others: int) -> tuple[int, int]:
    """How many night pictures and how many others a batch takes from pools of these sizes.

    In proportion to the pool, with at least NIGHT_FLOOR night ones; once the pool can fill two batches,
    at most half of each kind, so that a batch never repeats a picture of the one before.
    """
    total = nights + others
    if total <= BATCH_SIZE:
        return nights, others
    night_share = min(nights, max(round(BATCH_SIZE * nights / total), min(NIGHT_FLOOR, nights)))
    if total < 2 * BATCH_SIZE:
        return night_share, min(BATCH_SIZE - night_share, others)
    if nights:
        night_share = min(night_share, max(1, nights // 2))
    return night_share, min(BATCH_SIZE - night_share, max(1, others // 2) if others else 0)


def _slice(pictures: list[dict], share: int, batch: int) -> list[dict]:
    """The batch's `share` pictures, after those of the batches before it, starting over at the end."""
    if not share:
        return []
    start = batch * share
    return [pictures[(start + offset) % len(pictures)] for offset in range(share)]


def _batches(size: int, share: int) -> int:
    return math.ceil(size / share) if share else 1


def batch_payload(season: str, batch: int, seed: str) -> dict:
    """Batch number `batch` of the season's pool, in the order of `seed` (see the module's docstring)."""
    pool = season_pool(season)
    order = random.Random(f'{seed}:{season}')
    nights = [picture for picture in pool if picture['time_of_day'] == 'night']
    others = [picture for picture in pool if picture['time_of_day'] != 'night']
    order.shuffle(nights)
    order.shuffle(others)
    night_share, other_share = batch_shares(len(nights), len(others))
    batches = max(_batches(len(nights), night_share), _batches(len(others), other_share))
    batch %= batches
    images = _slice(nights, night_share, batch) + _slice(others, other_share, batch)
    random.Random(f'{seed}:{season}:{batch}').shuffle(images)
    return {
        'images': images,
        'season': season,
        'batch': batch,
        'next_batch': (batch + 1) % batches,
        'batches': batches,
        'total': len(pool),
        'seed': seed,
    }
