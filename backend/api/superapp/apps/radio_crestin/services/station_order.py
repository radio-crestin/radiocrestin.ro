"""A station's streams and playlist items in the order the apps get them, and moving one up or down that order.

The API sorts streams by `order` (whole numbers), then by id, and playlist items newest first: the highest
`playlist_item_order`, then the highest id (graphql/queries.py). `order` follows the order people edit, rounded (the
models' save). A move renumbers the station's rows in their new order, in whole numbers (streams 1, 2, 3…; playlist
items …3, 2, 1, the first the highest), so the admin's order and the apps' agree from then on.
"""
from dataclasses import dataclass

from django.db import transaction

from ..models import StationPlaylistItems, StationStreams


@dataclass(frozen=True)
class RowOrder:
    model: type
    field: str  # the order people edit
    by: tuple[str, ...]  # the API's

    def ordered_ids(self, station_id) -> list[int]:
        rows = self.model.objects.filter(station_id=station_id).order_by(*self.by)
        return list(rows.values_list('id', flat=True))

    def move(self, row, step: int) -> bool:
        """Swaps the row with its neighbour `step` (-1 up, 1 down) places away; False when there is none."""
        with transaction.atomic():
            rows = list(self.model.objects.select_for_update().filter(station_id=row.station_id).order_by(*self.by))
            at = next(index for index, each in enumerate(rows) if each.pk == row.pk)
            to = at + step
            if not 0 <= to < len(rows):
                return False
            rows[at], rows[to] = rows[to], rows[at]
            newest_first = self.by[0].startswith('-')
            for index, each in enumerate(rows):
                position = len(rows) - index if newest_first else index + 1
                if getattr(each, self.field) != position or each.order != position:
                    setattr(each, self.field, position)
                    each.save(update_fields=[self.field, 'order', 'updated_at'])  # the website rebuilds
        return True


STREAMS = RowOrder(StationStreams, 'station_stream_order', ('order', 'id'))
PLAYLIST_ITEMS = RowOrder(StationPlaylistItems, 'playlist_item_order', ('-playlist_item_order', '-id'))
