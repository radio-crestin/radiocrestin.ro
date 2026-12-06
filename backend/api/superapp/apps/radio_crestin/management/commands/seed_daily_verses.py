"""Loads the verses for the TV apps' verse of the day (seed_daily_verses.json).

366 well-known, encouraging verses (Psalms, Proverbs, the Prophets, the Gospels, the Epistles),
one for each day of a year, in the Romanian Corrected Cornilescu Version (RCCV, public domain).
The texts were taken once from bible-api.com (`/<reference>?translation=rccv`); running the seed
makes no network calls. Safe to run again: a verse already there (same reference) keeps its
Enabled choice, its date and its picture; only its text is brought up to date.
"""
import json
from pathlib import Path

from django.core.management.base import BaseCommand

from superapp.apps.radio_crestin.models import DailyVerse

DATA = Path(__file__).with_suffix('.json')


class Command(BaseCommand):
    help = "Load the verses of the day (idempotent; keeps each verse's Enabled choice, date and picture)."

    def handle(self, *args, **options):
        created = updated = 0
        for entry in json.loads(DATA.read_text()):
            _, was_created = DailyVerse.objects.update_or_create(
                reference=entry['reference'],
                defaults={'text': entry['text'], 'translation': entry['translation']},
            )
            created += was_created
            updated += not was_created
        self.stdout.write(self.style.SUCCESS(
            f"Daily verses: {created} added, {updated} already there."
        ))
