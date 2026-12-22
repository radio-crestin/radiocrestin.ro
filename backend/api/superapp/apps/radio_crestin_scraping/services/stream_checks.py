"""Checks the two ways a station is heard, each on its own (StationStreamCheck): its own server's stream and our HLS
copy of it. Every 5 minutes for every enabled station (check_station_streams), and for one with "Scrape now".

- The station's stream: the first bytes of its stream URL, as the uptime check asks for them, but an HTTP error
  (404, 500) is down. Not with the station's uptime checks off.
- Radio Creștin (HLS): a station with a live-streaming pod only. Its pod's /health, asked for at the public address
  so the way there is checked too: "ok", or 503 and what is wrong. It isn't a playlist, so nginx never writes it in the
  session log listeners are counted from (streaming/live_streaming/nginx/nginx.conf): no check counts as a listener.

The station's overall state (StationsUptime: the apps' "offline", the outages) is not touched.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import requests
from django.utils import timezone

from superapp.apps.radio_crestin.models import StationStreamCheck, StreamCheckKind

from ..scrapers.uptime import UptimeScraper

PODS_URL = 'https://live.radiocrestin.ro'
TIMEOUT = 3.0
AT_ONCE = 10
PROBLEM_LENGTH = StationStreamCheck._meta.get_field('problem').max_length


def check_own(station) -> str:
    """What is wrong with the station's own stream; '' when it plays."""
    answer = UptimeScraper()._check_stream_response(station.stream_url, timeout=TIMEOUT)
    if not answer['success']:
        return answer.get('error') or 'No answer'
    status = answer.get('status_code') or 0
    return f'HTTP {status}' if status >= 400 else ''


def check_hls(station) -> str:
    """What is wrong with our HLS of the station; '' when its pod says it is fine."""
    try:
        answer = requests.get(f'{PODS_URL}/{station.slug}/health', timeout=TIMEOUT,
                              headers={'User-Agent': 'Mozilla/5.0 (compatible; radio-crestin-scraper)'})
    except requests.exceptions.RequestException as error:
        return str(error) or 'No answer'
    if answer.status_code == 200:
        return ''
    # The pod's words; any other answer (a 404, Cloudflare's 5xx) is a page.
    words = answer.text.strip() if answer.status_code == 503 and '<' not in answer.text else ''
    return words or f'HTTP {answer.status_code}'


CHECKS = {StreamCheckKind.OWN: check_own, StreamCheckKind.HLS: check_hls}


def kinds_of(station) -> list[StreamCheckKind]:
    """What there is to check of an enabled station."""
    return ([StreamCheckKind.OWN] if station.check_uptime else []) + \
        ([StreamCheckKind.HLS] if station.has_live_pod else [])


def check(stations, now: datetime | None = None) -> int:
    """Checks these stations' streams, AT_ONCE at a time, and keeps what it found; the number of checks made. A check
    that no longer applies (the pod is gone, uptime checks turned off) is forgotten."""
    stations = [station for station in stations if not station.disabled]
    jobs = [(station, kind) for station in stations for kind in kinds_of(station)]
    # Only HTTP in the threads: no database connection is opened in them.
    with ThreadPoolExecutor(max_workers=AT_ONCE) as pool:
        problems = list(pool.map(lambda job: CHECKS[job[1]](job[0]), jobs))
    now = now or timezone.now()
    known = {(row.station_id, row.kind): row
             for row in StationStreamCheck.objects.filter(station__in=[station.pk for station in stations])}
    rows = []
    for (station, kind), problem in zip(jobs, problems, strict=True):
        before = known.pop((station.pk, kind.value), None)
        same = before is not None and before.is_up == (not problem)
        rows.append(StationStreamCheck(station=station, kind=kind, is_up=not problem, checked_at=now,
                                       status_since=before.status_since if same else now,
                                       problem=problem[:PROBLEM_LENGTH]))
    StationStreamCheck.objects.bulk_create(rows, update_conflicts=True, unique_fields=['station', 'kind'],
                                           update_fields=['is_up', 'status_since', 'checked_at', 'problem'])
    if known:
        StationStreamCheck.objects.filter(pk__in=[row.pk for row in known.values()]).delete()
    return len(rows)


__all__ = ['check', 'check_hls', 'check_own', 'kinds_of']
