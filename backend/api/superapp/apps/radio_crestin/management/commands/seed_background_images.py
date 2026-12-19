"""Loads the TV apps' background pictures (seed_background_images.json).

About 400 calm landscapes from Unsplash (Unsplash License only, never Unsplash+), with their photographers:
at least 40 for each season by day and 40 by night (snow, blossoms, sea and fields, foliage and fog; stars,
moon, aurora and dusk), and some for any season. Safe to run again: a picture already there keeps its row
and its Enabled choice; only its text is brought up to date. Its time of day and its season are set only while
they are still "any" (the default), and its starter categories (moods, made by migration 0088) only while it
has none, so an editor's choice stays.
"""
import json
from pathlib import Path

from django.core.management.base import BaseCommand

from superapp.apps.radio_crestin.models import BackgroundImage, ContentCategory, Season, TimeOfDay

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
                },
            )
            fill_defaults(image, time_of_day=entry['time_of_day'], season=entry.get('season', Season.ANY))
            if not image.categories.exists():
                image.categories.set(ContentCategory.objects.filter(slug__in=entry.get('categories', [])))
            created += was_created
            updated += not was_created
        self.stdout.write(self.style.SUCCESS(
            f"Background images: {created} added, {updated} already there."
        ))


def fill_defaults(image: BackgroundImage, time_of_day: str, season: str) -> None:
    """Sets the time of day and the season the seed gives, where the picture still has the default "any"."""
    changed = []
    if image.time_of_day == TimeOfDay.ANY and time_of_day != TimeOfDay.ANY:
        image.time_of_day = time_of_day
        changed.append('time_of_day')
    if image.season == Season.ANY and season != Season.ANY:
        image.season = season
        changed.append('season')
    if changed:
        image.save(update_fields=changed)
