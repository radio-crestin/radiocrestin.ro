"""Keeps each minute's Radio Creștin listeners (HLS), by station, for the Overview's and the station owners'
listener numbers over time (services/hls_listeners.py): every minute, behind SETUP_SCHEDULED_TASKS."""
from celery import shared_task

from ..services import hls_listeners


@shared_task(ignore_result=True, queue='priority', soft_time_limit=30, time_limit=45)
def record_hls_listeners():
    return hls_listeners.record()
