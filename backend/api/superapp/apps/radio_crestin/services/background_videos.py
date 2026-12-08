"""The TV apps' looping background videos, as /api/v1/background-videos/ serves them."""
from ..models import BackgroundVideo


def payload() -> dict:
    """Every enabled video, in admin order: the apps take the first of the kind the listener turned on."""
    videos = BackgroundVideo.objects.filter(enabled=True).order_by('order', 'id')
    return {
        'videos': [
            {
                'id': video.id,
                'slug': video.slug,
                'title': video.title,
                'kind': video.kind,
                'video_url': video.video_url,
                'poster_url': video.poster_url,
                'sound_url': video.sound_url,
                'author': video.author,
                'source_url': video.source_url,
            }
            for video in videos
        ],
    }
