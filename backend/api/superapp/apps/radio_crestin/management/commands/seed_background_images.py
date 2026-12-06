"""Loads the TV apps' starting background pictures (seed_background_images.json).

Seventy calm landscapes from Unsplash (Unsplash License), with their photographers: 32 for
the night (stars, moon, aurora, dusk), the others for the day. Safe to
run again: a picture already there keeps its row and its Enabled choice; only its text is
brought up to date. Each picture gets its starter categories (moods, made by migration 0088) only while
it has none, so an editor's choice stays.
"""
import json
from pathlib import Path

from django.core.management.base import BaseCommand

from superapp.apps.radio_crestin.models import BackgroundImage, ContentCategory

DATA = Path(__file__).with_suffix('.json')


class Command(BaseCommand):
    help = "Load the TV apps' background pictures (idempotent; keeps each picture's Enabled choice)."

    def handle(self, *args, **options):
        created = updated = 0
        for entry in json.loads(DATA.read_text()):
            image, was_created = BackgroundImage.objects.update_or_create(
                image_url=entry['image_url'],
                defaults={
                    'description': entry['description'],
                    'photographer': entry['photographer'],
                    'source_url': entry['source_url'],
                    'time_of_day': entry['time_of_day'],
                },
            )
            if not image.categories.exists():
                image.categories.set(ContentCategory.objects.filter(slug__in=entry.get('categories', [])))
            created += was_created
            updated += not was_created
        self.stdout.write(self.style.SUCCESS(
            f"Background images: {created} added, {updated} already there."
        ))
