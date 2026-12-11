import logging
from typing import Dict, Any
from django.db import transaction
from django.db.models import DateTimeField, F, Value
from django.db.models.functions import Coalesce
from django.conf import settings
from django.utils import timezone

from superapp.apps.radio_crestin.models import Stations, StationsUptime
from superapp.apps.radio_crestin.services import uptime
from ..utils.data_types import StationUptimeData

logger = logging.getLogger(__name__)


class UptimeService:
    """Service layer for station uptime operations"""

    @staticmethod
    def get_all_active_stations():
        """Get all active stations for uptime monitoring"""
        return Stations.objects.filter(disabled=False)

    @staticmethod
    def upsert_station_uptime(station_id: int, data: StationUptimeData) -> bool:
        """Upsert station uptime data.

        A station has one uptime row, which its latest_station_uptime points
        to from the moment it is created. Streaming pods report when their
        stream changes and at least every 60 s (~3,500 reports an hour), so
        the common case, a report of the state the row already has, is one
        UPDATE. A flip is a second UPDATE (it moves `status_since` to this
        report's time) and opens or closes the station's outage
        (radio_crestin services/uptime.py); the row is created, and linked,
        only the first time.
        """
        fields = {
            'timestamp': data.timestamp,
            'is_up': data.is_up,
            'latency_ms': data.latency_ms,
            'raw_data': data.raw_data,
        }
        try:
            rows = StationsUptime.objects.filter(station_id=station_id)
            # Rows from before status_since start counting at their next report.
            same = rows.filter(is_up=data.is_up).update(
                **fields, status_since=Coalesce(F('status_since'), Value(data.timestamp, DateTimeField())),
                updated_at=timezone.now())
            if not same:
                UptimeService._flip_or_create(station_id, fields, data)
            logger.debug(f"Uptime for station {station_id}: {'same state' if same else 'flipped or created'}")
            return True

        except Exception as error:
            if settings.DEBUG:
                raise
            logger.error(f"Error upserting station uptime for station {station_id}: {error}")
            return False

    @staticmethod
    @transaction.atomic
    def _flip_or_create(station_id: int, fields: Dict[str, Any], data: StationUptimeData) -> None:
        flipped = StationsUptime.objects.filter(station_id=station_id).exclude(is_up=data.is_up).update(
            **fields, status_since=data.timestamp, updated_at=timezone.now())
        if not flipped:
            UptimeService._create_station_uptime(station_id, fields, data.timestamp)
        if not data.is_up:
            uptime.went_down(station_id, data.timestamp, uptime.reason_of(data.raw_data))
        elif flipped:
            uptime.came_up(station_id, data.timestamp)

    @staticmethod
    @transaction.atomic
    def _create_station_uptime(station_id: int, fields: Dict[str, Any], since) -> None:
        # A report racing this one may have made the row: then only its fields change, never its status_since.
        uptime, _ = StationsUptime.objects.update_or_create(
            station_id=station_id, defaults=fields, create_defaults={**fields, 'status_since': since})
        Stations.objects.filter(id=station_id).update(latest_station_uptime=uptime)
