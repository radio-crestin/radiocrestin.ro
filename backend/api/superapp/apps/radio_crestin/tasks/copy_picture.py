"""Copies a TV picture into our bucket once it is saved (services/picture_copies.py): a background
picture, or a daily verse's picture. A picture that cannot be downloaded keeps no copy; the next save
or `manage.py copy_pictures` tries again."""
import logging

from celery import shared_task

from ..models import BackgroundImage, DailyVerse
from ..services.picture_copies import copy_picture

logger = logging.getLogger(__name__)


@shared_task(queue='priority', ignore_result=True)
def copy_background_image(image_id: int) -> None:
    image = BackgroundImage.objects.filter(id=image_id, copy_url='').first()
    if image:
        copy_and_record(BackgroundImage, image_id, image.image_url, 'image_url', 'copy_url')


@shared_task(queue='priority', ignore_result=True)
def copy_daily_verse_image(verse_id: int) -> None:
    verse = DailyVerse.objects.filter(id=verse_id, image_copy_url='').exclude(image_url='').first()
    if verse:
        copy_and_record(DailyVerse, verse_id, verse.image_url, 'image_url', 'image_copy_url')


def copy_and_record(model, pk: int, url: str, url_field: str, copy_field: str) -> bool:
    """Copies `url` and records the copy, unless the picture changed meanwhile."""
    copy = copy_picture(url)
    if not copy:
        logger.warning("Could not copy the picture %s of %s %s", url, model.__name__, pk)
        return False
    model.objects.filter(pk=pk, **{url_field: url}).update(**{copy_field: copy})
    return True
