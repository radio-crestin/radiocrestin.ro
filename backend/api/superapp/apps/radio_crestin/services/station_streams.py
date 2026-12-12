"""A station's streams in the order the apps try them, and moving one up or down that order.

The API sorts a station's streams by `order` (whole numbers), then by id (graphql/queries.py); `order` follows
`station_stream_order` (rounded, StationStreams.save). A move renumbers the station's streams 1, 2, 3… in their new
order, so the admin's order and the apps' agree from then on.
"""
from django.db import transaction

from ..models import StationStreams

ORDER = ('order', 'id')  # the API's


def ordered_ids(station_id) -> list[int]:
    return list(StationStreams.objects.filter(station_id=station_id).order_by(*ORDER).values_list('id', flat=True))


def move(stream: StationStreams, step: int) -> bool:
    """Swaps the stream with its neighbour `step` (-1 up, 1 down) places away; False when there is none."""
    with transaction.atomic():
        streams = list(StationStreams.objects.select_for_update().filter(station_id=stream.station_id).order_by(*ORDER))
        at = next(index for index, each in enumerate(streams) if each.pk == stream.pk)
        to = at + step
        if not 0 <= to < len(streams):
            return False
        streams[at], streams[to] = streams[to], streams[at]
        for position, each in enumerate(streams, start=1):
            if each.station_stream_order != position or each.order != position:
                each.station_stream_order = position
                each.save(update_fields=['station_stream_order', 'order', 'updated_at'])  # the website rebuilds
    return True
