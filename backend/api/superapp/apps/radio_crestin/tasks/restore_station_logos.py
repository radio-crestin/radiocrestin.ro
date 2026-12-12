"""Every hour, each station's logo is a file of our bucket that its URL names
(services/station_logos.py)."""
from celery import shared_task


@shared_task(ignore_result=True)
def restore_station_logos() -> dict:
    # Imported here: the service imports this package (tasks.copy_thumbnail).
    from ..services.station_logos import restore_missing_logos

    restored = restore_missing_logos()
    return {'copied': restored.copied, 'repointed': restored.repointed, 'lost': restored.lost}
