"""Fills the stations' listening days the history holds and that are not filled yet, as the hourly task does;
--again fills them all again (after a change to how they are counted). Safe to rerun."""
import time

from django.core.management.base import BaseCommand

from ...services import listening_days


class Command(BaseCommand):
    help = "Fills the stations' listening days (the partner portal's statistics) from the now-playing history."

    def add_arguments(self, parser):
        parser.add_argument('--again', action='store_true', help='Fill again the days already filled.')

    def handle(self, *args, **options):
        started = time.monotonic()
        days = listening_days.fill(again=options['again'])
        names = ', '.join(f'{day:%Y-%m-%d}' for day in days) or 'none'
        self.stdout.write(f'Days filled: {names} ({time.monotonic() - started:.1f} s)')
