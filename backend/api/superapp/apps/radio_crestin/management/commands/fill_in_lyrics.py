"""Looks up lyrics on LRCLIB now: for one song, a number of songs, or every song that has none.

The lookup the `fill-in-song-lyrics` Celery task ran every 10 minutes until 2026-12-12 (services/lrclib.py);
what it stores is never shown (services/song_lyrics_versions.py);
`--all` keeps going until every song was looked up, for a backfill faster than the task's.
"""
from django.core.management.base import BaseCommand, CommandError

from superapp.apps.radio_crestin.models import Songs
from superapp.apps.radio_crestin.services import lrclib


class Command(BaseCommand):
    help = "Fill in song lyrics from LRCLIB (lrclib.net): one song (--song-id) or the songs played lately."

    def add_arguments(self, parser):
        parser.add_argument('--song-id', type=int, help="Look up this song only.")
        parser.add_argument('--limit', type=int, default=200, help="Songs to look up at most (default 200).")
        parser.add_argument('--all', dest='everything', action='store_true',
                            help="Look up every song that has none, batch after batch, until none are left.")
        parser.add_argument('--workers', type=int, default=lrclib.WORKERS,
                            help=f"Requests in flight at once (default {lrclib.WORKERS}; 1 without an app key).")

    def handle(self, *args, song_id=None, limit=200, everything=False, workers=lrclib.WORKERS, **options):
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
        if everything:
            counts = lrclib.fill_in_for(None, workers=workers)
        else:
            counts = lrclib.fill_in(limit, workers=workers)
        self.stdout.write(self.style.SUCCESS(
            f"Looked up {counts['checked']} songs, found lyrics for {counts['found']}."))
        if counts['unreachable']:
            raise CommandError("LRCLIB could not be reached or refused us (see the log): is lrclib.net allowed "
                               "through the egress proxy, and are LRCLIB_APP_ID and LRCLIB_API_KEY right?")
