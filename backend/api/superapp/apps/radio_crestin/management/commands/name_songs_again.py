"""Names every song again by today's naming rules, from what a station first sent for it
(services/song_variants.py name_again): run it after the rules change, so songs made before take the new names.
Open it before running it.

    python manage.py name_songs_again                    # every song
    python manage.py name_songs_again --since 2026-12-09  # songs made since
"""
from django.core.management.base import BaseCommand
from django.utils.dateparse import parse_datetime, parse_date

from ...models import Songs
from ...services import song_variants


class Command(BaseCommand):
    help = "Name every song again by today's naming rules, from what a station first sent for it."

    def add_arguments(self, parser):
        parser.add_argument('--since', help='Only songs made since this date or time (ISO).')

    def handle(self, *args, since=None, **options):
        songs = Songs.objects.order_by('pk')
        if since:
            songs = songs.filter(created_at__gte=parse_datetime(since) or parse_date(since))
        done = song_variants.name_again(songs)
        self.stdout.write(', '.join(f'{what}: {count}' for what, count in sorted(done.items())) or 'nothing changed')
