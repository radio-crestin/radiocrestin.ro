"""The TV apps' looping background videos, as /api/v1/background-videos/ serves them.

Every file of our bucket reaches the apps through our CDN (cdn.radiocrestin.ro), which Cloudflare keeps a
year: the files live in a folder named by their version, so a new version is a new address.
"""
from ..models import BackgroundVideo
from ..utils.cdn_proxy import cdn_file_url, proxy_image_url

# The poster shows only while the video starts: a 1080p screen's picture is enough.
POSTER_WIDTH = 1920


def _quality(quality: dict) -> dict:
    return {**quality, 'url': cdn_file_url(quality.get('url'))}


def _video(video: BackgroundVideo) -> dict:
    return {
        'id': video.id,
        'slug': video.slug,
        'title': video.title,
        'kind': video.kind,
        # A file every app version downloads and loops; newer apps stream `hls_url` first, then keep
        # the quality that fits the TV.
        'video_url': cdn_file_url(video.video_url),
        'hls_url': cdn_file_url(video.hls_url),
        'qualities': [_quality(quality) for quality in video.qualities or []],
        'poster_url': video.poster_url and proxy_image_url(video.poster_url, width=POSTER_WIDTH, format='webp'),
        'sound_url': cdn_file_url(video.sound_url),
        'author': video.author,
        'source_url': video.source_url,
    }


def payload() -> dict:
    """Every enabled video, in admin order: the apps take the first of the kind the listener turned on."""
    videos = BackgroundVideo.objects.filter(enabled=True).order_by('order', 'id')
    return {'videos': [_video(video) for video in videos]}
