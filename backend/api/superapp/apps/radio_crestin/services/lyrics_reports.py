"""Listeners' reports of wrong lyrics (`LyricsReport`), sent from the apps."""
from django.db import IntegrityError, transaction
from django.utils import timezone

from ..models import LyricsReport
from ..models.lyrics_reports import forget_open_reports_count


def upsert(song, device_id: str, **fields) -> tuple[LyricsReport, bool]:
    """The device's report of `song`, created or replaced by this one: (report, created).

    A report sent again is news: it comes back to the top of the list, open again if it was resolved.
    """
    values = {**fields, 'reported_at': timezone.now(), 'resolved': False, 'resolved_at': None}
    try:
        with transaction.atomic():
            return LyricsReport.objects.update_or_create(song=song, device_id=device_id, defaults=values)
    except IntegrityError:
        # The same device's report of the same song, created by a request that ran alongside.
        LyricsReport.objects.filter(song=song, device_id=device_id).update(**values)
        forget_open_reports_count()
        return LyricsReport.objects.get(song=song, device_id=device_id), False
