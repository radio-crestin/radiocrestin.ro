"""Looks up lyrics on LRCLIB now, for one song or for the songs played lately that have none.

The same lookup the `fill-in-song-lyrics` Celery task runs every 10 minutes (services/lrclib.py).
"""
from django.core.management.base import BaseCommand, CommandError

from superapp.apps.radio_crestin.models import Songs
from superapp.apps.radio_crestin.services import lrclib


class Command(BaseCommand):
    help = "Fill in song lyrics from LRCLIB (lrclib.net): one song (--song-id) or the songs played lately."

    def add_arguments(self, parser):
        parser.add_argument('--song-id', type=int, help="Look up this song only.")
        parser.add_argument('--limit', type=int, default=200, help="Songs to look up at most (default 200).")

    def handle(self, *args, song_id=None, limit=200, **options):
        if song_id:
            song = Songs.objects.select_related('artist').filter(id=song_id).first()
            if not song:
                raise CommandError(f"No song {song_id}.")
            if song.has_lyrics:
                self.stdout.write(f"{song} already has lyrics.")
                return
            found = lrclib.upsert(song)
            if found is None:
                raise CommandError("LRCLIB could not be reached.")
            self.stdout.write(f"{song}: {'lyrics found' if found else 'no lyrics'}.")
            return
        counts = lrclib.fill_in(limit)
        self.stdout.write(self.style.SUCCESS(
            f"Looked up {counts['checked']} songs, found lyrics for {counts['found']}."))
        if counts['unreachable']:
            raise CommandError("LRCLIB could not be reached; is lrclib.net allowed through the egress proxy?")
