import json
import logging
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx
from django.utils import timezone

from .base import BaseScraper
from ..utils.data_types import StationNowPlayingData
from ..utils.formatters import DataFormatter

logger = logging.getLogger(__name__)

# A title the server dates after its own clock's now is not trusted; its Date
# header has whole seconds, so up to a second of that is rounding.
DATE_HEADER_ROUNDING = timedelta(seconds=1)


def played_url(stats_url: str) -> Optional[str]:
    """The server's list of its last titles (/played) beside its /stats; None
    for an address that is not a /stats one."""
    parts = urlsplit(stats_url)
    path = parts.path.rstrip('/')
    if not path.endswith('/stats') and path != 'stats':
        return None
    query = [(key, value) for key, value in parse_qsl(parts.query) if key == 'sid']
    query.append(('type', 'json'))
    return urlunsplit((parts.scheme, parts.netloc, path[:-len('stats')] + 'played',
                       urlencode(query), ''))


def title_started_at(played: Any, title: str, server_date: Optional[str],
                     now: datetime) -> Optional[datetime]:
    """When `title` began on our clock, `now`, from the server's /played list.

    The list dates each title by the server's own clock, which can be far off
    ours (RVE Sibiu's and Flăcăra Rusaliilor's ran 979 s slow on 2026-12-12),
    so the title's age is measured on that clock, against the Date header of
    the same answer. None when the newest title is another one (the song
    changed between the two requests) or the answer can't say.
    """
    if not isinstance(played, list) or not title or not server_date:
        return None
    entries = [entry for entry in played
               if isinstance(entry, dict) and isinstance(entry.get('playedat'), (int, float))]
    if not entries:
        return None
    newest = max(entries, key=lambda entry: entry['playedat'])
    if str(newest.get('title', '')).strip() != title.strip():
        return None
    try:
        server_now = parsedate_to_datetime(server_date)
    except (TypeError, ValueError):
        return None
    age = server_now - datetime.fromtimestamp(newest['playedat'], tz=server_now.tzinfo)
    if age < -DATE_HEADER_ROUNDING:
        return None
    return now - max(age, timedelta(0))


class ShoutcastScraper(BaseScraper):
    """Scraper for Shoutcast stats JSON API"""

    def get_scraper_type(self) -> str:
        return "shoutcast"

    def extract_data(self, response_data: Any, config=None) -> StationNowPlayingData:
        """Extract data from Shoutcast JSON response"""
        # Convert JSON string to dict if needed
        if isinstance(response_data, str):
            try:
                response_data = json.loads(response_data)
            except (json.JSONDecodeError, ValueError):
                return StationNowPlayingData(current_song=None, listeners=None)

        if not isinstance(response_data, dict):
            return StationNowPlayingData(current_song=None, listeners=None)

        raw_title = response_data.get("songtitle", "")
        song_name, artist = DataFormatter.parse_title_artist(raw_title, config)

        song_data = self._create_song_data(
            name=song_name,
            artist=artist,
            raw_title=raw_title
        )

        listeners = response_data.get("currentlisteners")
        if listeners is not None:
            try:
                listeners = int(listeners)
            except (ValueError, TypeError):
                listeners = None

        return StationNowPlayingData(
            current_song=song_data,
            listeners=listeners,
            raw_data=[response_data]
        )

    def date_song(self, client: httpx.Client, url: str, data: StationNowPlayingData) -> None:
        """Dates the song by when the server began its title (/played), so a
        station without our HLS doesn't show it up to a scrape interval late."""
        title = data.current_song.raw_title if data.current_song else None
        address = played_url(url)
        if not title or not address:
            return
        try:
            response = client.get(address)
            response.raise_for_status()
            played = response.json()
        except (httpx.HTTPError, ValueError) as error:
            logger.info("No /played list at %s: %s", address, error)
            return
        data.song_started_at = title_started_at(played, title, response.headers.get('date'),
                                                timezone.now())

    async def _make_request(self, client, url: str, **kwargs):
        """Override to set appropriate headers for Shoutcast"""
        headers = {
            'Content-Type': 'application/json;charset=UTF-8',
        }
        headers.update(kwargs.get('headers', {}))
        kwargs['headers'] = headers
        return await super()._make_request(client, url, **kwargs)
