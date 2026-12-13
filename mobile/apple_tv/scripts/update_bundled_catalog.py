#!/usr/bin/env python3
"""Refreshes the station list shipped inside the Apple TV app.

The app falls back to it only when the API does not answer and no catalog
was saved by an earlier launch (a first launch during a maintenance, a cache
tvOS purged): live API, then the saved catalog, then this file. It holds
what playback needs and nothing that goes stale: the stations the Apple TV
may show (`platforms` lists `apple_tv`, or is absent), their streams, logos,
playlists and loudness gains, and the categories they are filed under. No
songs, uptime, listeners or reviews.

Run it from anywhere; it rewrites the file in place:

    python3 apple_tv/scripts/update_bundled_catalog.py
    python3 apple_tv/scripts/update_bundled_catalog.py --from saved.json
    python3 apple_tv/scripts/update_bundled_catalog.py --check

With no argument it asks the public API (`GET /api/v1/stations`). `--from`
takes a file instead: a saved answer of that endpoint, or the catalog the
app saved (`Library/Caches/station-catalog.json` in its container), for
when the API is down. `--check` exits 1 if the file would change. A
maintenance answer, an error or an empty list never replaces the file.
Python 3 standard library only.
"""
import argparse
import datetime
import json
import pathlib
import sys
import time
import urllib.error
import urllib.request

API = "https://api.radiocrestin.ro/api/v1/stations"
OUTPUT = (
    pathlib.Path(__file__).resolve().parent.parent
    / "RadioCrestinTV" / "Resources" / "bundled-catalog.json"
)

# What a station keeps: what `Station` decodes, less what goes stale.
STATION_FIELDS = (
    "id", "slug", "title", "order", "thumbnail_url", "station_type",
    "platforms", "audio_gain_db", "playlist_refresh_seconds",
    "station_streams", "playlist_items",
)
STREAM_FIELDS = ("order", "type", "stream_url")
GROUP_FIELDS = ("id", "slug", "name", "order")


def fetch_api():
    """The API's answer, or exits when it gives none."""
    url = f"{API}?timestamp={int(time.time()) // 10 * 10}"
    request = urllib.request.Request(
        url, headers={"Accept": "application/json",
                      "User-Agent": "radio-crestin-tv-catalog-script"}
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.load(response), url
    except urllib.error.HTTPError as error:
        notice = error.headers.get("X-Maintenance")
        reason = f"under maintenance ({notice})" if notice else f"HTTP {error.code}"
        sys.exit(f"The API is {reason}: the file stays as it is. "
                 "Use --from with a saved catalog.")
    except (urllib.error.URLError, TimeoutError) as error:
        sys.exit(f"The API did not answer ({error}): the file stays as it is.")


def catalog_of(payload):
    """The `stations` and `station_groups` of an API answer or a saved
    catalog."""
    data = payload.get("data", payload) if isinstance(payload, dict) else None
    if not isinstance(data, dict) or not isinstance(data.get("stations"), list):
        sys.exit("No station list in the input: the file stays as it is.")
    return data["stations"], data.get("station_groups") or []


def shows_on_apple_tv(station):
    platforms = station.get("platforms")
    return platforms is None or "apple_tv" in platforms


def stripped_station(station):
    kept = {key: station[key] for key in STATION_FIELDS if key in station}
    kept["station_streams"] = [
        {key: stream[key] for key in STREAM_FIELDS}
        for stream in station.get("station_streams") or []
        if stream.get("stream_url")
    ]
    if not kept.get("playlist_items"):
        kept.pop("playlist_items", None)
    return kept


def stripped_group(group, station_ids):
    kept = {key: group[key] for key in GROUP_FIELDS}
    kept["station_to_station_groups"] = [
        {"station_id": member["station_id"]}
        for member in group.get("station_to_station_groups") or []
        if member.get("station_id") in station_ids
    ]
    return kept


def bundled(payload, source):
    stations, groups = catalog_of(payload)
    kept = [stripped_station(s) for s in stations if shows_on_apple_tv(s)]
    if not kept:
        sys.exit("No station the Apple TV may show: the file stays as it is.")
    ids = {station["id"] for station in kept}
    return {
        "source": source,
        "written_at": datetime.datetime.now(datetime.timezone.utc)
        .replace(microsecond=0).isoformat(),
        "stations": kept,
        "station_groups": [stripped_group(g, ids) for g in groups],
    }


def serialized(catalog):
    return json.dumps(catalog, ensure_ascii=False, indent=1) + "\n"


def same_content(old_text, catalog):
    """Whether the file already holds `catalog`, whenever it was saved."""
    try:
        old = json.loads(old_text)
    except ValueError:
        return False
    keys = ("stations", "station_groups")
    return all(old.get(key) == catalog[key] for key in keys)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--from", dest="source", type=pathlib.Path,
                        help="a saved API answer or app catalog to use")
    parser.add_argument("--check", action="store_true",
                        help="exit 1 if the file would change")
    args = parser.parse_args()

    if args.source:
        payload = json.loads(args.source.read_text(encoding="utf-8"))
        catalog = bundled(payload, f"file {args.source.name}")
    else:
        payload, url = fetch_api()
        catalog = bundled(payload, API)

    old = OUTPUT.read_text(encoding="utf-8") if OUTPUT.exists() else ""
    if same_content(old, catalog):
        print(f"{OUTPUT.name}: up to date ({len(catalog['stations'])} stations)")
        return
    if args.check:
        sys.exit(f"{OUTPUT.name} would change: run the script without --check")
    OUTPUT.write_text(serialized(catalog), encoding="utf-8")
    print(f"{OUTPUT.name}: {len(catalog['stations'])} stations, "
          f"{len(catalog['station_groups'])} categories")


if __name__ == "__main__":
    main()
