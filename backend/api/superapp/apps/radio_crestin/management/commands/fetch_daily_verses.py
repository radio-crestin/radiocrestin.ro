"""Fetches the WhatsApp groups' verse of the day (resursecrestine.ro) now, as the nightly job does.

    python manage.py fetch_daily_verses

The feed holds only the current day's verse (no other day can be fetched, so no backfill); it is stored
under the day the feed gives it. Safe to run again: the day is updated and keeps its picture and its
Enabled choice.
"""
import requests
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from superapp.apps.radio_crestin.services import daily_verse_sync
from superapp.apps.radio_crestin.services.daily_verse import day_in_romania


class Command(BaseCommand):
    help = "Fetch the verse of the day the WhatsApp groups get (resursecrestine.ro), for the day its feed shows."

    def handle(self, *args, **options):
        today = day_in_romania(timezone.now())
        try:
            verse = daily_verse_sync.sync(today)
        except (requests.RequestException, daily_verse_sync.SiteAnswerError) as error:
            raise CommandError(f'resursecrestine.ro: {error}') from error

        self.stdout.write(f'{verse.date}  {verse.reference} ({verse.translation})  {verse.text}')
        if verse.date < today:
            self.stdout.write(self.style.WARNING(
                f'The feed still shows the verse of {verse.date}, not of today ({today}): run it again later.'
            ))
        self.stdout.write(self.style.SUCCESS(f'Verse of the day stored for {verse.date}.'))
