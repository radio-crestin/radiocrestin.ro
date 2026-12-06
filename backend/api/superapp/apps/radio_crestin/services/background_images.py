"""The TV apps' background pictures, as /api/v1/background-images/ serves them."""
from urllib.parse import urlencode, urlsplit

from ..models import BackgroundImage

UNSPLASH_HOST = 'images.unsplash.com'


def sized_url(image_url: str, width: int) -> str:
    """An Unsplash picture at `width` pixels (Unsplash resizes on request); other URLs as they are."""
    if urlsplit(image_url).hostname != UNSPLASH_HOST:
        return image_url
    base = image_url.split('?', 1)[0]
    return f"{base}?{urlencode({'w': width, 'q': 80, 'fm': 'jpg', 'fit': 'crop'})}"


def payload() -> dict:
    """Every enabled picture, in admin order; the apps shuffle them and pick day or night themselves."""
    images = BackgroundImage.objects.filter(enabled=True).order_by('id')
    return {
        'images': [
            {
                'id': image.id,
                'url': image.image_url,
                'description': image.description,
                'photographer': image.photographer,
                'source_url': image.source_url,
                'time_of_day': image.time_of_day,
            }
            for image in images
        ],
    }
