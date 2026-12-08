"""Loads the TV apps' looping background videos (seed_background_videos.json): three fireplaces.

The videos are from Pexels (Pexels License: free in an app, no attribution needed, may be modified); their
sound, a fire crackling, is a Creative Commons 0 recording from Freesound. Each entry names its sources and
its license.

Without --media-base-url the rows point at the sources' own files (for local development: no seamless loop,
and the sound is the whole 6-minute recording). In production our own copies are served: the seamless
1080p loops, their posters and the 2-minute crackle loop, uploaded to the public bucket; give the folder's
URL and the rows point there, e.g.

    manage.py seed_background_videos \\
        --media-base-url https://fsn1.your-objectstorage.com/prod-rke2-radiocrestin-admin-storage/public/background-videos/

Safe to run again: a video already there (by slug) keeps its Enabled choice; its text and URLs are
brought up to date.
"""
import json
from pathlib import Path

from django.core.management.base import BaseCommand

from superapp.apps.radio_crestin.models import BackgroundVideo

DATA = Path(__file__).with_suffix('.json')


def media_urls(entry: dict, media_base_url: str | None) -> dict:
    """The video, poster and sound URLs: our copies under `media_base_url`, or else the sources'."""
    if not media_base_url:
        return entry['sources']
    base = media_base_url.rstrip('/') + '/'
    return {name: base + file for name, file in entry['files'].items()}


class Command(BaseCommand):
    help = "Load the TV apps' background videos (idempotent; keeps each video's Enabled choice)."

    def add_arguments(self, parser):
        parser.add_argument(
            '--media-base-url',
            help="The public folder holding our copies (fireplace-hearth.mp4, …); without it, the sources' URLs.",
        )

    def handle(self, *args, **options):
        created = updated = 0
        for entry in json.loads(DATA.read_text()):
            urls = media_urls(entry, options.get('media_base_url'))
            _, was_created = BackgroundVideo.objects.update_or_create(
                slug=entry['slug'],
                defaults={
                    'title': entry['title'],
                    'kind': entry['kind'],
                    'order': entry['order'],
                    'video_url': urls['video'],
                    'poster_url': urls['poster'],
                    'sound_url': urls['sound'],
                    'author': entry['author'],
                    'source_url': entry['source_url'],
                    'sound_source_url': entry['sound_source_url'],
                    'license_note': entry['license_note'],
                },
            )
            created += was_created
            updated += not was_created
        self.stdout.write(self.style.SUCCESS(
            f"Background videos: {created} added, {updated} already there."
        ))
