"""Fetches versete-biblice.ro's verses of the day now, as the nightly `sync-daily-verses` job does.

    python manage.py fetch_daily_verses                            # today (in Romania)
    python manage.py fetch_daily_verses --date 2026-12-05          # one day
    python manage.py fetch_daily_verses --date 2026-12-01 --days 31  # a backfill

Safe to run again: a day already there is updated and keeps its picture and its Enabled choice.
"""
from datetime import date, timedelta

import requests
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from superapp.apps.radio_crestin.services import daily_verse_sync
from superapp.apps.radio_crestin.services.daily_verse import day_in_romania


class Command(BaseCommand):
    help = "Fetch versete-biblice.ro's verse of the day for a date (default: today in Romania), or several days."

    def add_arguments(self, parser):
        parser.add_argument('--date', type=date.fromisoformat, help="First day, YYYY-MM-DD (default: today).")
        parser.add_argument('--days', type=int, default=1, help="How many days from --date (default: 1).")

    def handle(self, *args, **options):
        first_day = options['date'] or day_in_romania(timezone.now())
        if options['days'] < 1:
            raise CommandError('--days must be at least 1')
        last_day = first_day + timedelta(days=options['days'] - 1)
        try:
            verses = daily_verse_sync.sync(first_day, last_day)
        except (requests.RequestException, daily_verse_sync.SiteAnswerError) as error:
            raise CommandError(f'versete-biblice.ro: {error}') from error

        for verse in verses:
            self.stdout.write(f'{verse.date}  {verse.reference} ({verse.translation})  {verse.text}')
        found = {verse.date for verse in verses}
        days = (first_day + timedelta(days=n) for n in range(options['days']))
        missing = [day.isoformat() for day in days if day not in found]
        if missing:
            self.stdout.write(self.style.WARNING(
                f"versete-biblice.ro has no verse for {len(missing)} day(s): {', '.join(missing)}"
            ))
        self.stdout.write(self.style.SUCCESS(f'Daily verses: {len(verses)} stored.'))
