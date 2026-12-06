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
from django.db.models import F

from superapp.apps.radio_crestin.models import DailyVerse

DATA = Path(__file__).with_suffix('.json')


class Command(BaseCommand):
    help = "Load the verses of the day (idempotent; keeps each verse's Enabled choice, date and picture)."

    def handle(self, *args, **options):
        created = updated = 0
        for entry in json.loads(DATA.read_text()):
            was_created = self.upsert(entry)
            created += was_created
            updated += not was_created
        self.stdout.write(self.style.SUCCESS(
            f"Daily verses: {created} added, {updated} already there."
        ))

    def upsert(self, entry):
        """Updates the seed's own verse, also once an admin gave it a date; a verse the morning sync
        brought (another translation) is not ours. Returns whether the verse was created."""
        own = DailyVerse.objects.filter(reference=entry['reference'], translation=entry['translation'])
        verse = own.order_by(F('date').asc(nulls_first=True), 'id').first()
        if verse is None:
            DailyVerse.objects.create(
                reference=entry['reference'], text=entry['text'], translation=entry['translation'])
            return True
        verse.text = entry['text']
        verse.save(update_fields=['text', 'updated_at'])
        return False
