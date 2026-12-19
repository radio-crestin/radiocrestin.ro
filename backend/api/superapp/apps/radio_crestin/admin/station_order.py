"""Move up / Move down in the "…" of a station's streams and playlist items (services/station_order.py): POSTed from
the row's menu on the station's page (a GET asks first), hidden at the ends, back to the station's page with a toast."""
from django.contrib import messages
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from unfold.decorators import action


class MovesInStationOrder:
    """An admin of a station's ordered rows: `row_order` (a services.station_order.RowOrder), `row_section` (the
    station page's section they are in)."""

    row_order = None
    row_section = 'listening'
    moved_words = (_("Moved up."), _("Moved down."))  # the toast after each
    actions_detail = [{'title': _("Order"), 'items': ['move_up', 'move_down']}]

    @action(description=_("Move up"), url_path='move-up', permissions=['move_up'], icon='arrow_upward')
    def move_up(self, request, object_id):
        return self._moved(request, object_id, -1, self.moved_words[0])

    @action(description=_("Move down"), url_path='move-down', permissions=['move_down'], icon='arrow_downward')
    def move_down(self, request, object_id):
        return self._moved(request, object_id, 1, self.moved_words[1])

    def has_move_up_permission(self, request, object_id=None):
        return self._can_move(request, object_id, -1)

    def has_move_down_permission(self, request, object_id=None):
        return self._can_move(request, object_id, 1)

    def _can_move(self, request, object_id, step):
        """Whoever may change it, while a row is there to swap with (none above the first, below the last)."""
        row = self.get_object(request, object_id) if object_id is not None else None
        if not self.has_change_permission(request, row):
            return False
        if row is None:
            return object_id is None
        ids = self._order_of(request, row.station_id)
        return 0 <= ids.index(row.pk) + step < len(ids)

    def _order_of(self, request, station_id):
        """The station's rows in the apps' order, read once a request (each row's menu asks)."""
        known = request.__dict__.setdefault(f'_order_{self.model._meta.model_name}', {})
        if station_id not in known:
            known[station_id] = self.row_order.ordered_ids(station_id)
        return known[station_id]

    def _moved(self, request, object_id, step, done):
        row = self.get_object(request, object_id)
        if self.row_order.move(row, step):
            self.log_change(request, row, str(done))
            messages.success(request, done)
        station = reverse(f'{self.admin_site.name}:radio_crestin_stations_change', args=(row.station_id,))
        return redirect(f'{station}#ui-{self.row_section}')
