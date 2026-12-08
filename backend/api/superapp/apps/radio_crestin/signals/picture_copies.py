"""Every saved TV picture gets its copy in our bucket (tasks/copy_picture.py): a new one, or one whose
image URL changed, which also drops the copy of the old picture."""
from django.db import transaction
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from ..models import BackgroundImage, DailyVerse


def _forget_copy_of_a_changed_picture(instance, url_field: str, copy_field: str) -> None:
    if not instance.pk:
        return
    old_url = type(instance).objects.filter(pk=instance.pk).values_list(url_field, flat=True).first()
    if old_url is not None and old_url != getattr(instance, url_field):
        setattr(instance, copy_field, '')


@receiver(pre_save, sender=BackgroundImage)
def background_image_changed(sender, instance, **kwargs):
    _forget_copy_of_a_changed_picture(instance, 'image_url', 'copy_url')


@receiver(pre_save, sender=DailyVerse)
def daily_verse_image_changed(sender, instance, **kwargs):
    _forget_copy_of_a_changed_picture(instance, 'image_url', 'image_copy_url')


@receiver(post_save, sender=BackgroundImage)
def copy_background_image_later(sender, instance, **kwargs):
    from ..tasks.copy_picture import copy_background_image

    if instance.image_url and not instance.copy_url:
        transaction.on_commit(lambda: copy_background_image.delay(instance.pk))


@receiver(post_save, sender=DailyVerse)
def copy_daily_verse_image_later(sender, instance, **kwargs):
    from ..tasks.copy_picture import copy_daily_verse_image

    if instance.image_url and not instance.image_copy_url:
        transaction.on_commit(lambda: copy_daily_verse_image.delay(instance.pk))
