"""Copies every thumbnail still on another site into our bucket.

New thumbnails are copied as stations report them (services/thumbnail_copies.py);
this copies the ones named before, copies again the iTunes covers copied smaller
than they are now asked for, and brings station logos that are only in an older
bucket into ours. Safe to run again: it skips what is copied.

    python manage.py copy_thumbnails --limit 20   # a sample first
    python manage.py copy_thumbnails --workers 4
"""
from concurrent.futures import ThreadPoolExecutor

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import connection

from ...models import SongThumbnailChecks, Songs, StationPlaylistItems, Stations, StationsNowPlaying
from ...services.thumbnail_copies import DOWNLOADED, ITUNES_COVER_SIDE, is_remote
from ...tasks.copy_thumbnail import _download, copy_thumbnail

THUMBNAIL_HOLDERS = (Songs, StationsNowPlaying, StationPlaylistItems)
CHUNK = 1000


def named_remote_urls() -> set[str]:
    """Every remote thumbnail URL a song, now-playing row or playlist item names."""
    urls = set()
    for model in THUMBNAIL_HOLDERS:
        urls.update(model.objects.filter(thumbnail_url__startswith='http')
                    .values_list('thumbnail_url', flat=True).distinct())
    return {url for url in urls if is_remote(url)}


def _chunks(items: list) -> list[list]:
    return [items[i:i + CHUNK] for i in range(0, len(items), CHUNK)]


def urls_to_copy() -> list[str]:
    """The named remote URLs never downloaded (services/thumbnail_copies.DOWNLOADED)."""
    downloaded = set(SongThumbnailChecks.objects.filter(DOWNLOADED).values_list('url', flat=True))
    return sorted(named_remote_urls() - downloaded)


def small_itunes_copies() -> list[str]:
    """iTunes cover URLs copied smaller than ITUNES_COVER_SIDE (before it was asked for)."""
    return sorted(SongThumbnailChecks.objects.filter(
        url__contains='.mzstatic.com/', width__lt=ITUNES_COVER_SIDE, height__lt=ITUNES_COVER_SIDE,
    ).values_list('url', flat=True))


def _copy_in_thread(url: str, again: bool) -> None:
    try:
        copy_thumbnail(url, again=again)
    finally:
        connection.close()  # the worker thread's own connection


class Command(BaseCommand):
    help = "Copies every remote thumbnail into our bucket (services/thumbnail_copies.py)."

    def add_arguments(self, parser):
        parser.add_argument('--workers', type=int, default=4, help="Downloads at once.")
        parser.add_argument('--limit', type=int, default=0, help="Copy at most this many URLs (0: all).")

    def handle(self, *args, workers, limit, **options):
        self._move_station_logos_into_our_bucket()
        self._repoint_at_existing_copies(named_remote_urls())
        urls = urls_to_copy()[:limit or None]
        self.stdout.write(f"{len(urls)} remote thumbnail URL(s) to copy, {workers} at once")
        self._copy(urls, workers)
        self._report(urls)
        larger = small_itunes_copies()[:limit or None]
        self.stdout.write(f"{len(larger)} iTunes cover(s) to copy again at {ITUNES_COVER_SIDE} px")
        self._copy(larger, workers, again=True)

    def _copy(self, urls: list[str], workers: int, again: bool = False):
        with ThreadPoolExecutor(max_workers=workers) as pool:
            copying = (pool.map(_copy_in_thread, urls, [again] * len(urls)) if workers > 1
                       else (copy_thumbnail(url, again=again) for url in urls))
            for count, _ in enumerate(copying, start=1):
                if count % 500 == 0:
                    self.stdout.write(f"  {count}/{len(urls)}")

    def _move_station_logos_into_our_bucket(self):
        """A station whose thumbnail_url names its upload in an older bucket:
        the file is copied into ours under the same name, as it is."""
        for station in Stations.objects.exclude(thumbnail='').exclude(thumbnail__isnull=True):
            ours = station.thumbnail.url
            if station.thumbnail_url == ours:
                continue
            storage = station.thumbnail.storage
            if not storage.exists(station.thumbnail.name):
                content = _download(station.thumbnail_url).content if station.thumbnail_url else None
                if content is None:
                    self.stderr.write(f"{station.slug}: {station.thumbnail.name} is in no bucket we can read")
                    continue
                storage.save(station.thumbnail.name, ContentFile(content))
            Stations.objects.filter(pk=station.pk).update(thumbnail_url=ours)
            self.stdout.write(f"{station.slug}: logo now {ours}")

    def _repoint_at_existing_copies(self, named: set[str]):
        """Rows still naming a URL copied already: a report that raced the copy wrote it back."""
        for chunk in _chunks(sorted(named)):
            copies = SongThumbnailChecks.objects.filter(url__in=chunk, copy_url__isnull=False)
            for url, copy_url in copies.values_list('url', 'copy_url'):
                Songs.objects.filter(thumbnail_url=url).update(thumbnail_url=copy_url)
                StationsNowPlaying.objects.filter(thumbnail_url=url).update(thumbnail_url=copy_url)

    def _report(self, urls: list[str]):
        copied = placeholders = gone = source_bytes = copy_bytes = 0
        for chunk in _chunks(urls):
            checks = SongThumbnailChecks.objects.filter(url__in=chunk)
            for copy_url, is_placeholder, source, size in checks.values_list(
                    'copy_url', 'is_placeholder', 'source_bytes', 'copy_bytes'):
                placeholders += is_placeholder
                gone += source == 0 and not is_placeholder
                if copy_url:
                    copied += 1
                    source_bytes += source or 0
                    copy_bytes += size or 0
        megabytes = 1024 * 1024
        self.stdout.write(self.style.SUCCESS(
            f"Copied {copied} ({source_bytes / megabytes:.1f} MB as sent, {copy_bytes / megabytes:.1f} MB stored), "
            f"{placeholders} station logo(s) removed, {gone} deleted at their source and removed, "
            f"{len(urls) - copied - placeholders - gone} not copied (download failed or not a picture). "
            f"Still to copy (downloads that failed): {len(urls_to_copy())}."))
