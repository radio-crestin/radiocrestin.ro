"""Copies every TV picture that has no copy in our bucket yet: the background pictures and the daily
verses' pictures (services/picture_copies.py). Saving a picture copies it already; run this once after
the deploy that brought the copies, and again if some failed.

    manage.py copy_pictures [--limit 50]
"""
from django.core.management.base import BaseCommand

from ...models import BackgroundImage, DailyVerse
from ...tasks.copy_picture import copy_and_record


class Command(BaseCommand):
    help = "Copy the TV pictures (background pictures, daily verse pictures) into our bucket, for our CDN."

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=0, help="At most this many pictures (0: all).")

    def handle(self, *args, limit=0, **options):
        pending = [
            (BackgroundImage, image.pk, image.image_url, 'image_url', 'copy_url')
            for image in BackgroundImage.objects.filter(copy_url='').order_by('id')
        ] + [
            (DailyVerse, verse.pk, verse.image_url, 'image_url', 'image_copy_url')
            for verse in DailyVerse.objects.filter(image_copy_url='').exclude(image_url='').order_by('id')
        ]
        if limit:
            pending = pending[:limit]
        copied = sum(copy_and_record(*picture) for picture in pending)
        self.stdout.write(self.style.SUCCESS(
            f"Pictures: {copied} copied, {len(pending) - copied} failed, of {len(pending)} without a copy."
        ))
