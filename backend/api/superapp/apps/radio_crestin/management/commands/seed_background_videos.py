"""Loads the TV apps' looping background videos (seed_background_videos.json): one fireplace.

The video is from Pexels (Pexels License: free in an app, no attribution needed, may be modified). It has
no sound: the fire's crackle, played under the radio, was taken away on 2026-12-12 (the user: "stop it's
audio, remove it from the app and from the video"). Each entry names its sources and its license.

Our own copies live in the public bucket, in a folder named by their version (the entry's `folder`): the
seamless 4K loop as HLS in four qualities and its poster (how they are made and uploaded:
backend/tools/background_videos/README.md). With S3 configured (production)
the rows point there, and the API hands them out through our CDN; locally, without S3, they point at the
sources' own files (no HLS, no seamless loop, the whole 6-minute recording). --media-base-url names the
bucket's public root by hand, e.g.

    manage.py seed_background_videos \\
        --media-base-url https://fsn1.your-objectstorage.com/radiocrestin-admin-public/public/

Safe to run again: a video already there (by slug) keeps its Enabled choice; its text and URLs are
brought up to date. The `retired` videos are turned off (not deleted: an editor can turn one on again).
"""
import json
from pathlib import Path

from django.core.management.base import BaseCommand

from superapp.apps.radio_crestin.models import BackgroundVideo
from superapp.apps.radio_crestin.utils.cdn_proxy import public_bucket_url

DATA = Path(__file__).with_suffix('.json')


def bucket_root(media_base_url: str | None) -> str | None:
    """Where our copies' folders are: the given root, else the public bucket's when it is S3."""
    root = media_base_url or public_bucket_url()
    return root.rstrip('/') + '/' if root.startswith('https://') else None


def media(entry: dict, root: str | None) -> dict:
    """The row's file fields: our copies under `root`, or else the sources' (no HLS)."""
    if not root:
        sources = entry['sources']
        return {'video_url': sources['video'], 'poster_url': sources['poster'], 'sound_url': '',
                'hls_url': '', 'qualities': []}
    folder = root + entry['folder']
    files = entry['files']
    qualities = [
        {**{key: value for key, value in quality.items() if key != 'file'}, 'url': folder + quality['file']}
        for quality in entry['qualities']
    ]
    return {'video_url': folder + files['video'], 'poster_url': folder + files['poster'],
            'sound_url': '', 'hls_url': folder + files['hls'], 'qualities': qualities}


class Command(BaseCommand):
    help = "Load the TV apps' background videos (idempotent; keeps each video's Enabled choice)."

    def add_arguments(self, parser):
        parser.add_argument(
            '--media-base-url',
            help="The public bucket's root holding our copies' folders; by default the public storage's, if S3.",
        )

    def handle(self, *args, **options):
        data = json.loads(DATA.read_text())
        root = bucket_root(options.get('media_base_url'))
        created = updated = 0
        for entry in data['videos']:
            _, was_created = BackgroundVideo.objects.update_or_create(
                slug=entry['slug'],
                defaults={
                    'title': entry['title'],
                    'kind': entry['kind'],
                    'order': entry['order'],
                    **media(entry, root),
                    'author': entry['author'],
                    'source_url': entry['source_url'],
                    'sound_source_url': '',
                    'license_note': entry['license_note'],
                },
            )
            created += was_created
            updated += not was_created
        retired = BackgroundVideo.objects.filter(slug__in=data['retired'], enabled=True).update(enabled=False)
        self.stdout.write(self.style.SUCCESS(
            f"Background videos: {created} added, {updated} already there, {retired} turned off "
            f"({'our copies' if root else 'the sources'})."
        ))
