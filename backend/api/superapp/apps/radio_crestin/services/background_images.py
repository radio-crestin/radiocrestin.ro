"""The TV apps' background pictures, as /api/v1/background-images/ serves them."""
from urllib.parse import urlencode, urlsplit

from ..models import BackgroundImage
from . import content_categories

UNSPLASH_HOST = 'images.unsplash.com'


def sized_url(image_url: str, width: int) -> str:
    """An Unsplash picture at `width` pixels (Unsplash resizes on request); other URLs as they are."""
    if urlsplit(image_url).hostname != UNSPLASH_HOST:
        return image_url
    base = image_url.split('?', 1)[0]
    return f"{base}?{urlencode({'w': width, 'q': 80, 'fm': 'jpg', 'fit': 'crop'})}"


def payload() -> dict:
    """Every enabled picture, in admin order; the apps shuffle them and pick day or night themselves.

    `categories` (slugs) came later: the apps show the pictures sharing one with the song heard more often,
    and older apps ignore it.
    """
    images = BackgroundImage.objects.filter(enabled=True).order_by('id').prefetch_related(
        content_categories.prefetch(),
    )
    return {
        'images': [
            {
                'id': image.id,
                'url': image.image_url,
                'description': image.description,
                'photographer': image.photographer,
                'source_url': image.source_url,
                'time_of_day': image.time_of_day,
                'categories': content_categories.slugs(image),
            }
            for image in images
        ],
    }
