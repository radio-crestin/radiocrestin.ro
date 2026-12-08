"""Remote thumbnails are copied into our bucket, compressed, and served by the
CDN by their path there (services/thumbnail_copies.py, utils/cdn_proxy.py)."""
import hashlib
import io
from importlib import import_module
from unittest.mock import patch

from django.core.cache import cache
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from PIL import Image

from ..models import Songs, SongThumbnailChecks, StationPlaylistItems, Stations, StationsNowPlaying
from ..services.thumbnail_copies import MAX_SIDE, compress
from ..utils.cdn_proxy import metadata_song_thumbnail_url, proxy_image_url
from .helpers import BUCKET_URL, OurBucket, make_station, report

copy_task = import_module('superapp.apps.radio_crestin.tasks.copy_thumbnail')

COVER = 'https://pictures.aripisprecer.ro/general/az_42798_Diana.png'
SAME_COVER_ELSEWHERE = 'https://is4-ssl.mzstatic.com/image/thumb/Music2/v4/source/600x600bb.png'
VIDEO_THUMBNAIL = 'https://i.ytimg.com/vi/abcdefghijk/hqdefault.jpg'
LOCMEM_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}


def picture(size=(800, 600), format='PNG', mode='RGB', noise=False, **options) -> bytes:
    """A smooth gradient (compresses well), or noise (barely compresses)."""
    image = Image.effect_noise(size, 80) if noise else Image.linear_gradient('L').resize(size)
    buffer = io.BytesIO()
    image.convert(mode).save(buffer, format, **options)
    return buffer.getvalue()


def opened(content: bytes) -> Image.Image:
    return Image.open(io.BytesIO(content))


class CompressTests(SimpleTestCase):
    def test_png_photo_becomes_a_smaller_webp_of_the_same_size(self):
        original = picture(format='PNG')
        kept = compress(original)
        self.assertEqual((kept.extension, kept.width, kept.height), ('webp', 800, 600))
        self.assertLess(len(kept.content), len(original) * 0.9)
        self.assertEqual(opened(kept.content).format, 'WEBP')

    def test_a_well_compressed_jpeg_is_kept_as_it_is(self):
        original = picture(format='JPEG', noise=True, quality=40)
        kept = compress(original)
        self.assertEqual((kept.content, kept.extension), (original, 'jpg'))

    def test_a_picture_larger_than_the_cdn_serves_is_shrunk(self):
        kept = compress(picture(size=(4096, 1024), format='JPEG', quality=95))
        self.assertEqual((kept.extension, kept.width, kept.height), ('webp', MAX_SIDE, 512))

    def test_a_rotated_photo_is_stored_upright(self):
        image = Image.linear_gradient('L').resize((400, 200)).convert('RGB')
        exif = image.getexif()
        exif[0x0112] = 6  # rotate 90° clockwise to view
        buffer = io.BytesIO()
        image.save(buffer, 'JPEG', exif=exif, quality=40)
        kept = compress(buffer.getvalue())
        self.assertEqual((kept.extension, kept.width, kept.height), ('webp', 200, 400))

    def test_transparency_survives(self):
        logo = Image.new('RGBA', (300, 300), (200, 30, 30, 255))
        logo.putalpha(Image.linear_gradient('L').resize((300, 300)))
        buffer = io.BytesIO()
        logo.save(buffer, 'PNG')
        kept = opened(compress(buffer.getvalue()).content)
        self.assertEqual(kept.mode, 'RGBA')
        self.assertEqual(kept.getpixel((150, 0))[3], 0)

    def test_cmyk_jpeg_becomes_rgb(self):
        kept = compress(picture(size=(3000, 300), format='JPEG', mode='CMYK'))
        self.assertEqual(opened(kept.content).mode, 'RGB')

    def test_what_is_no_picture_is_not_kept(self):
        svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>'
        for content in (b'<html>Not found</html>', svg, b'', picture(format='BMP')):
            with self.subTest(content=content[:20]):
                self.assertIsNone(compress(content))


class CdnUrlTests(OurBucket, SimpleTestCase):
    def test_a_file_of_our_bucket_is_served_by_its_path_unsigned(self):
        self.assertEqual(proxy_image_url(f'{BUCKET_URL}thumbnails/ab.webp', width=250, format='webp'),
                         'https://cdn.radiocrestin.ro/thumbnails/ab.webp?w=250&f=webp')
        self.assertEqual(proxy_image_url(f'{BUCKET_URL}stations/r%C4%83.png'),
                         'https://cdn.radiocrestin.ro/stations/r%C4%83.png')

    @override_settings(CDN_SIGNING_SECRET='secret')
    def test_a_remote_picture_is_signed_until_it_is_copied(self):
        url = proxy_image_url(COVER, width=250)
        self.assertTrue(url.startswith('https://cdn.radiocrestin.ro/?url=https%3A%2F%2Fpictures'))
        self.assertIn('&sig=', url)
        self.assertTrue(url.endswith('&w=250'))


class CopyThumbnailTaskTests(OurBucket, TestCase):
    def setUp(self):
        super().setUp()
        self.songs = [Songs.objects.create(name=f'Diana {i}', thumbnail_url=COVER) for i in (1, 2)]
        self.other = Songs.objects.create(name='Other', thumbnail_url=SAME_COVER_ELSEWHERE)
        StationsNowPlaying.objects.create(
            station=make_station('aripi'), timestamp=timezone.now(), thumbnail_url=COVER, raw_data={})

    def _copy(self, url, content):
        download = content if isinstance(content, copy_task.Download) else copy_task.Download(content=content)
        with patch.object(copy_task, '_download', return_value=download) as downloading:
            copy_task.copy_thumbnail(url)
        return downloading

    def test_every_song_showing_the_url_shows_our_copy(self):
        original = picture()
        self._copy(COVER, original)
        copy_url = f'{BUCKET_URL}thumbnails/{hashlib.sha256(original).hexdigest()}.webp'
        self.assertEqual({s.thumbnail_url for s in Songs.objects.filter(name__startswith='Diana')}, {copy_url})
        self.assertEqual(StationsNowPlaying.objects.get().thumbnail_url, copy_url)
        check = SongThumbnailChecks.objects.get(url=COVER)
        self.assertEqual((check.copy_url, check.width, check.height, check.source_bytes),
                         (copy_url, 800, 600, len(original)))
        self.assertLess(check.copy_bytes, check.source_bytes)
        self.assertEqual(metadata_song_thumbnail_url(copy_url),
                         f'https://cdn.radiocrestin.ro/thumbnails/{check.sha256}.webp?w=250&f=webp')

    def test_one_picture_under_two_urls_is_stored_once(self):
        original = picture()
        self._copy(COVER, original)
        self._copy(SAME_COVER_ELSEWHERE, original)
        self.other.refresh_from_db()
        self.assertEqual(self.other.thumbnail_url, Songs.objects.get(name='Diana 1').thumbnail_url)
        self.assertEqual(len(self.bucket.listdir('thumbnails')[1]), 1)

    def test_a_check_from_before_copies_is_copied(self):
        SongThumbnailChecks.objects.create(url=COVER, sha256='0' * 64, is_placeholder=False)
        self._copy(COVER, picture()).assert_called_once()
        self.assertIsNotNone(SongThumbnailChecks.objects.get(url=COVER).copy_url)

    def test_a_file_that_is_no_picture_is_downloaded_once(self):
        self._copy(COVER, b'<html>gone</html>')
        self._copy(COVER, b'<html>gone</html>').assert_not_called()
        self.assertEqual(Songs.objects.get(name='Diana 1').thumbnail_url, COVER)
        self.assertIsNone(SongThumbnailChecks.objects.get(url=COVER).copy_url)


class ReportedCopyTests(OurBucket, TestCase):
    def setUp(self):
        super().setUp()
        make_station('pod-station')

    def test_a_report_of_a_copied_url_stores_our_copy(self):
        copy_url = f'{BUCKET_URL}thumbnails/{"a" * 64}.webp'
        SongThumbnailChecks.objects.create(url=COVER, sha256='a' * 64, is_placeholder=False,
                                           copy_url=copy_url, source_bytes=10)
        with patch.object(copy_task.copy_thumbnail, 'delay') as delay:
            with self.captureOnCommitCallbacks(execute=True):
                result = report('pod-station', 'Cover Song', thumbnail_url=COVER)
        self.assertEqual(Songs.objects.get(id=result['song_id']).thumbnail_url, copy_url)
        delay.assert_not_called()

    def test_our_own_files_are_never_downloaded(self):
        with patch.object(copy_task.copy_thumbnail, 'delay') as delay:
            with self.captureOnCommitCallbacks(execute=True):
                report('pod-station', 'Uploaded', thumbnail_url=f'{BUCKET_URL}songs/uploaded.jpg')
        delay.assert_not_called()


@override_settings(CACHES=LOCMEM_CACHE, CDN_SIGNING_SECRET='secret',
                   DEBUG_TOOLBAR_CONFIG={"SHOW_TOOLBAR_CALLBACK": lambda request: False})
class PlaylistItemThumbnailTests(OurBucket, TestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.station = make_station('videos')

    def _served(self):
        response = self.client.get('/graphql', {'query': '{ stations { playlist_items { thumbnail_url } } }'})
        return response.json()['data']['stations'][0]['playlist_items'][0]['thumbnail_url']

    def test_a_saved_item_has_its_thumbnail_copied(self):
        with patch.object(copy_task.copy_thumbnail, 'delay') as delay:
            with self.captureOnCommitCallbacks(execute=True):
                StationPlaylistItems.objects.create(station=self.station, type='youtube', url='https://youtu.be/x',
                                                    thumbnail_url=VIDEO_THUMBNAIL)
        delay.assert_called_once_with(VIDEO_THUMBNAIL)

    def test_the_api_serves_our_copy_through_the_cdn(self):
        StationPlaylistItems.objects.create(station=self.station, type='youtube', url='https://youtu.be/x',
                                            thumbnail_url=VIDEO_THUMBNAIL)
        self.assertIn('/?url=https%3A%2F%2Fi.ytimg.com', self._served())
        SongThumbnailChecks.objects.create(url=VIDEO_THUMBNAIL, sha256='b' * 64, is_placeholder=False,
                                           copy_url=f'{BUCKET_URL}thumbnails/{"b" * 64}.jpg', source_bytes=10)
        cache.clear()
        self.assertEqual(self._served(), f'https://cdn.radiocrestin.ro/thumbnails/{"b" * 64}.jpg')


class CopyThumbnailsCommandTests(OurBucket, TestCase):
    def _run(self, files):
        def download(url):
            return copy_task.Download(content=files(url))

        out = io.StringIO()
        with patch.object(copy_task, '_download', side_effect=download):
            with patch('superapp.apps.radio_crestin.management.commands.copy_thumbnails._download',
                       side_effect=download):
                call_command('copy_thumbnails', workers=1, stdout=out, stderr=io.StringIO())
        return out.getvalue()

    def test_copies_every_remote_thumbnail_and_skips_them_the_next_time(self):
        Songs.objects.create(name='Song', thumbnail_url=COVER)
        Songs.objects.create(name='Bare file name', thumbnail_url='cover.jpg')
        StationPlaylistItems.objects.create(station=make_station('videos'), type='youtube',
                                            url='https://youtu.be/x', thumbnail_url=VIDEO_THUMBNAIL)
        files = {COVER: picture(), VIDEO_THUMBNAIL: picture(size=(480, 360), format='JPEG')}
        output = self._run(files.get)
        self.assertIn('Copied 2', output)
        self.assertIn('Still to copy (downloads that failed): 0.', output)
        self.assertEqual(StationPlaylistItems.objects.get().thumbnail_url, VIDEO_THUMBNAIL)  # as its editor gave it
        self.assertTrue(Songs.objects.get(name='Song').thumbnail_url.startswith(f'{BUCKET_URL}thumbnails/'))
        self.assertEqual(Songs.objects.get(name='Bare file name').thumbnail_url, 'cover.jpg')
        self.assertIn('0 remote thumbnail URL(s) to copy', self._run(files.get))

    def test_a_station_logo_only_in_an_older_bucket_is_brought_into_ours(self):
        old_url = 'https://fsn1.your-objectstorage.com/old-bucket/public/stations/unison.png'
        logo = picture(size=(256, 256))
        station = make_station('radio-unison', thumbnail='stations/unison.png', thumbnail_url=old_url)
        Stations.objects.filter(pk=station.pk).update(thumbnail_url=old_url)  # save() would correct it
        self._run({old_url: logo}.get)
        station.refresh_from_db()
        self.assertEqual(station.thumbnail_url, f'{BUCKET_URL}stations/unison.png')
        with self.bucket.open('stations/unison.png') as stored:
            self.assertEqual(stored.read(), logo)


class DeletedAtTheSourceTests(OurBucket, TestCase):
    def setUp(self):
        super().setUp()
        self.song = Songs.objects.create(name='Gone', thumbnail_url=COVER)
        make_station('pod-station')

    def test_a_deleted_file_is_removed_from_songs_and_never_downloaded_again(self):
        with patch.object(copy_task, '_download', return_value=copy_task.Download(gone=True)) as download:
            copy_task.copy_thumbnail(COVER)
            copy_task.copy_thumbnail(COVER)
        download.assert_called_once()
        self.song.refresh_from_db()
        self.assertIsNone(self.song.thumbnail_url)
        self.assertEqual(SongThumbnailChecks.objects.get(url=COVER).source_bytes, 0)
        result = report('pod-station', 'Gone again', thumbnail_url=COVER)
        self.assertIsNone(Songs.objects.get(id=result['song_id']).thumbnail_url)


class FakeResponse:
    def __init__(self, status, body=b'', location=None):
        self.status_code, self.headers = status, {'location': location} if location else {}
        self.is_redirect = location is not None
        self.raw = io.BytesIO(body)
        self.raw.read = lambda amount=-1, decode_content=False, _read=self.raw.read: _read(amount)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class DownloadTests(SimpleTestCase):
    ART = 'https://radio.radioelroi.com/api/station/radio_elroi/art/aff6b1cc-17961621'

    def _download(self, *responses):
        with patch.object(copy_task, '_is_public_http_url', return_value=True), \
                patch.object(copy_task.requests, 'get', side_effect=list(responses)) as get:
            return copy_task._download(self.ART), get

    def test_a_redirect_to_a_station_default_art_is_a_placeholder(self):
        download, get = self._download(FakeResponse(302, location='/static/uploads/radio_elroi/album_art.1.png'))
        self.assertTrue(download.placeholder)
        get.assert_called_once()

    def test_a_redirect_to_a_picture_is_followed(self):
        download, get = self._download(FakeResponse(302, location='https://cdn.test/a.jpg'),
                                       FakeResponse(200, b'jpeg bytes'))
        self.assertEqual(download.content, b'jpeg bytes')
        self.assertEqual(get.call_args.args[0], 'https://cdn.test/a.jpg')

    def test_redirects_stop_after_three(self):
        download, get = self._download(*[FakeResponse(302, location='https://cdn.test/loop')] * 4)
        self.assertEqual(download, copy_task.Download())
        self.assertEqual(get.call_count, 4)

    def test_deleted_files_are_gone_but_a_plain_403_is_not(self):
        access_denied = b'<?xml version="1.0"?><Error><Code>AccessDenied</Code></Error>'
        self.assertTrue(self._download(FakeResponse(403, access_denied))[0].gone)
        self.assertTrue(self._download(FakeResponse(404))[0].gone)
        self.assertEqual(self._download(FakeResponse(403, b'Forbidden'))[0], copy_task.Download())
        self.assertEqual(self._download(FakeResponse(503))[0], copy_task.Download())


ITUNES_100 = 'https://is1-ssl.mzstatic.com/image/thumb/Music4/v4/cover.tif/100x100bb.jpg'
ITUNES_600 = 'https://is1-ssl.mzstatic.com/image/thumb/Music4/v4/cover.tif/600x600bb.jpg'


class ItunesCoverTests(OurBucket, TestCase):
    def setUp(self):
        super().setUp()
        self.song = Songs.objects.create(name='Shepherd Boy', thumbnail_url=ITUNES_100)

    def _copy(self, files, again=False):
        def download(url):
            return copy_task.Download(content=files.get(url))

        with patch.object(copy_task, '_download', side_effect=download) as downloading:
            copy_task.copy_thumbnail(ITUNES_100, again=again)
        return [call.args[0] for call in downloading.call_args_list]

    def test_the_600_px_cover_is_copied_whatever_size_the_url_names(self):
        self.assertEqual(self._copy({ITUNES_600: picture(size=(600, 600))}), [ITUNES_600])
        self.assertEqual(SongThumbnailChecks.objects.get(url=ITUNES_100).width, 600)

    def test_the_named_size_when_the_600_px_one_fails(self):
        self.assertEqual(self._copy({ITUNES_100: picture(size=(100, 100))}), [ITUNES_600, ITUNES_100])
        self.assertEqual(SongThumbnailChecks.objects.get(url=ITUNES_100).width, 100)

    def test_a_small_copy_is_copied_again_and_songs_follow(self):
        self._copy({ITUNES_100: picture(size=(100, 100))})
        small_copy = Songs.objects.get(pk=self.song.pk).thumbnail_url
        out = io.StringIO()
        with patch.object(copy_task, '_download',
                          side_effect=lambda url: copy_task.Download(content=picture(size=(600, 600)))):
            call_command('copy_thumbnails', workers=1, stdout=out, stderr=io.StringIO())
        self.assertIn('1 iTunes cover(s) to copy again at 600 px', out.getvalue())
        self.song.refresh_from_db()
        self.assertNotEqual(self.song.thumbnail_url, small_copy)
        self.assertEqual(SongThumbnailChecks.objects.get(url=ITUNES_100).width, 600)
