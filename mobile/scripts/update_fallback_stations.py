#!/usr/bin/env python3
"""Refreshes the station list shipped inside the Flutter app.

`assets/fallback-stations.json` is what a first launch shows until the API
answers, and all it has while the API is down (later launches start from the
list saved on the device). It holds what the list and playback need and
nothing that goes stale: no songs, listeners, posts or reviews.

The logos are the website's own copies, which Cloudflare serves without our
server: a station the website doesn't show has none and keeps the API's.

Run it from anywhere; it rewrites the file in place:

    python3 scripts/update_fallback_stations.py
    python3 scripts/update_fallback_stations.py --from saved.json
    python3 scripts/update_fallback_stations.py --check

`--from` takes a saved answer of `GET /api/v1/stations`; `--check` exits 1
if the file would change. An error or an empty list never replaces the file.
Python 3 standard library only.
"""
import argparse
import json
import pathlib
import sys

MOBILE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(MOBILE / "apple_tv" / "scripts"))
from update_bundled_catalog import catalog_of, fetch_api  # noqa: E402

OUTPUT = MOBILE / "assets" / "fallback-stations.json"
SITE = "https://www.radiocrestin.ro"

# The fields of `lib/queries/getStations.graphql` that don't go stale; the
# app's parser needs the others too, so `fallback_station` adds them empty
# (but for `hls_dvr_stream_url`, optional and not played yet).
STATION_FIELDS = (
    "id", "slug", "order", "title", "website", "email", "thumbnail_url",
    "station_type", "platforms", "audio_gain_db", "playlist_refresh_seconds",
)
STREAM_FIELDS = ("order", "type", "stream_url")
GROUP_FIELDS = ("id", "name", "order", "slug")


def fallback_station(station):
    kept = {key: station.get(key) for key in STATION_FIELDS}
    if "web" in (station.get("platforms") or ["web"]):
        kept["thumbnail_url"] = f"{SITE}/station-thumbnails/{station['slug']}.webp"
    kept["station_streams"] = [
        {key: stream[key] for key in STREAM_FIELDS}
        for stream in station["station_streams"]
    ]
    if station.get("playlist_items"):
        kept["playlist_items"] = station["playlist_items"]
    return kept | {
        "total_listeners": None, "description": None,
        "description_action_title": None, "description_link": None,
        "feature_latest_post": False, "facebook_page_id": None, "posts": [],
        "uptime": {"is_up": True, "latency_ms": 0, "timestamp": ""},
        "now_playing": None, "reviews": [],
    }


def fallback_group(group, station_ids):
    return {key: group[key] for key in GROUP_FIELDS} | {
        "station_to_station_groups": [
            {"station_id": member["station_id"], "order": member["order"]}
            for member in group["station_to_station_groups"]
            if member["station_id"] in station_ids  # not the hidden ones
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--from", dest="source", type=pathlib.Path,
                        help="a saved API answer to use")
    parser.add_argument("--check", action="store_true",
                        help="exit 1 if the file would change")
    args = parser.parse_args()

    payload = (json.loads(args.source.read_text(encoding="utf-8"))
               if args.source else fetch_api()[0])
    stations, groups = catalog_of(payload)
    if not stations:
        sys.exit("The station list is empty: the file stays as it is.")
    ids = {station["id"] for station in stations}
    data = {"stations": [fallback_station(s) for s in stations],
            "station_groups": [fallback_group(g, ids) for g in groups]}
    text = json.dumps({"data": data}, ensure_ascii=False, indent=2) + "\n"

    if OUTPUT.read_text(encoding="utf-8") == text:
        print(f"{OUTPUT.name}: up to date ({len(stations)} stations)")
        return
    if args.check:
        sys.exit(f"{OUTPUT.name} would change: run the script without --check")
    OUTPUT.write_text(text, encoding="utf-8")
    print(f"{OUTPUT.name}: {len(stations)} stations, {len(groups)} categories")


if __name__ == "__main__":
    main()
