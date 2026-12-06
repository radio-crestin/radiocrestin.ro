"""Loads the TV apps' starting background pictures (seed_background_images.json).

Seventy calm landscapes from Unsplash (Unsplash License), with their photographers: 32 for
the night (stars, moon, aurora, dusk), the others for the day. Safe to
run again: a picture already there keeps its row and its Enabled choice; only its text is
brought up to date.
"""
import json
from pathlib import Path

from django.core.management.base import BaseCommand

from superapp.apps.radio_crestin.models import BackgroundImage

DATA = Path(__file__).with_suffix('.json')


class Command(BaseCommand):
    help = "Load the TV apps' background pictures (idempotent; keeps each picture's Enabled choice)."

    def handle(self, *args, **options):
        created = updated = 0
        for entry in json.loads(DATA.read_text()):
            _, was_created = BackgroundImage.objects.update_or_create(
                image_url=entry['image_url'],
                defaults={
                    'description': entry['description'],
                    'photographer': entry['photographer'],
                    'source_url': entry['source_url'],
                    'time_of_day': entry['time_of_day'],
                },
            )
            created += was_created
            updated += not was_created
        self.stdout.write(self.style.SUCCESS(
            f"Background images: {created} added, {updated} already there."
        ))
