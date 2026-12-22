"""
Station listing page — serves an index of all active streaming stations.

Polls the Django GraphQL API for stations with transcoding enabled
and serves an HTML listing page at /. The page of a public station without
transcoding (/<slug>/) opens its page on the website.

Runs on port 8080.
"""

import html
import logging
import os
import sys
import time
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlsplit

import requests

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    stream=sys.stdout,
)
log = logging.getLogger("station-listing")

GRAPHQL_ENDPOINT = os.environ.get("GRAPHQL_ENDPOINT", "http://web:8080/v1/graphql")
INGRESS_HOST = os.environ.get("INGRESS_HOST", "live.radiocrestin.ro")
WEBSITE_URL = os.environ.get("WEBSITE_URL", "https://www.radiocrestin.ro").rstrip("/")
REFRESH_INTERVAL = int(os.environ.get("REFRESH_INTERVAL", "60"))

STATIONS_QUERY = """
query {
    stations(order_by: {order: asc}) {
        slug
        title
        stream_url
        transcode_enabled
        platforms
    }
}
"""

_stations: list[dict] = []
# slug -> its page on the website, for the stations shown there that have no live-streaming pod.
_website_pages: dict[str, str] = {}
_html_cache: str = ""


def fetch_stations():
    global _stations, _website_pages, _html_cache
    try:
        resp = requests.post(
            GRAPHQL_ENDPOINT,
            json={"query": STATIONS_QUERY},
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()
        if "errors" in data:
            log.error("GraphQL errors: %s", data["errors"])
            return
        all_stations = data.get("data", {}).get("stations", [])
        _stations = [s for s in all_stations if s.get("transcode_enabled")]
        _website_pages = {
            s["slug"]: f"{WEBSITE_URL}/{s['slug']}/"
            for s in all_stations
            if not s.get("transcode_enabled") and "web" in (s.get("platforms") or [])
        }
        _html_cache = build_html(_stations)
        log.info("Refreshed station list: %d stations", len(_stations))
    except Exception as e:
        log.error("Failed to fetch stations: %s", e)


PAGE_STYLE = """
  body { font-family: system-ui, sans-serif; background: #1a1a2e; color: #e0e0e0; margin: 0; padding: 20px; }
  h1 { color: #00d4ff; font-size: 22px; }
  table { border-collapse: collapse; width: 100%; margin-top: 16px; }
  th { text-align: left; padding: 8px 12px; background: #0f3460; color: #888; font-size: 12px; text-transform: uppercase; }
  td { padding: 8px 12px; border-bottom: 1px solid #333; }
  a { color: #00d4ff; text-decoration: none; }
  a:hover { text-decoration: underline; }
  code { background: #0a0a1a; padding: 2px 6px; border-radius: 3px; font-size: 13px; }
  .count { color: #888; font-size: 14px; margin-left: 8px; }
"""


def page(title, body):
    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{title}</title>
<style>{PAGE_STYLE}</style>
</head>
<body>
{body}
</body>
</html>"""


def first_segment(path):
    """"/radio-x/index.m3u8?y" -> "radio-x"; "/hls/radio-x/" -> "radio-x"."""
    parts = [part for part in urlsplit(path).path.split("/") if part]
    if parts[:1] == ["hls"]:
        parts = parts[1:]
    return parts[0] if parts else ""


def website_page(path):
    """The website's page for a station's own page here ("/<slug>/", "/hls/<slug>/") when no pod serves it, else None:
    a playlist or a segment stays a 404, a player can't use a web page."""
    parts = [part for part in urlsplit(path).path.split("/") if part]
    if len(parts) > (2 if parts[:1] == ["hls"] else 1):
        return None
    return _website_pages.get(first_segment(path))


def build_not_found_html(path):
    """A station without a live-streaming pod (disabled, private, live transcoding off) or an unknown address lands
    here, unless website_page has a page for it: the station pods' ingresses route only their own slugs, the listing
    everything else."""
    slug = html.escape(first_segment(path))
    named = f" for <code>{slug}</code>" if slug else ""
    return page("No live stream — Radio Crestin", f"""<h1>No live stream{named}</h1>
<p>We don't stream this station here: it is turned off, private, or its live transcoding is off.
Its listeners play it from its own stream.</p>
<p><a href="/">All live streams</a></p>""")


def build_html(stations):
    rows = []
    for s in stations:
        slug = s["slug"]
        title = html.escape(s.get("title") or slug)
        base = f"https://{INGRESS_HOST}/{slug}"
        # The pods' playlists (live_streaming/nginx/nginx.conf); Opus was removed with DASH.
        rows.append(
            f'<tr>'
            f'<td><a href="{base}/">{title}</a></td>'
            f'<td><code>{slug}</code></td>'
            f'<td><a href="{base}/aac/index.m3u8">AAC+</a></td>'
            f'<td><a href="{base}/master.m3u8">Master</a></td>'
            f'<td><a href="{base}/index.m3u8">Compatible</a></td>'
            f'<td><a href="{base}/">Player</a></td>'
            f'</tr>'
        )
    table_rows = "\n".join(rows)
    return page("Radio Crestin Live Streams", f"""<h1>Radio Crestin Live Streams <span class="count">({len(stations)} stations)</span></h1>
<table>
<tr><th>Station</th><th>Slug</th><th>AAC+ HLS</th><th>Master</th><th>Compatible</th><th>Player</th></tr>
{table_rows}
</table>""")


def refresh_loop():
    while True:
        fetch_stations()
        time.sleep(REFRESH_INTERVAL)


class ListingHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ("/", "/index.html"):
            self.respond(200, "text/html; charset=utf-8", _html_cache or "<h1>Loading...</h1>", cache_seconds=30)
        elif path == "/health":
            self.respond(200, "text/plain", "ok")
        elif page_url := website_page(self.path):
            # Temporary: turning live transcoding on gives the station a page here.
            self.respond(302, "text/plain", "", cache_seconds=30, location=page_url)
        else:
            self.respond(404, "text/html; charset=utf-8", build_not_found_html(self.path), cache_seconds=30)

    def respond(self, status, content_type, text, cache_seconds=0, location=None):
        body = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if location:
            self.send_header("Location", location)
        if cache_seconds:
            self.send_header("Cache-Control", f"public, max-age={cache_seconds}")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass


def main():
    log.info("Station listing server starting")
    log.info("GraphQL: %s", GRAPHQL_ENDPOINT)
    log.info("Host: %s", INGRESS_HOST)

    # Initial fetch
    fetch_stations()

    # Background refresh
    t = threading.Thread(target=refresh_loop, daemon=True)
    t.start()

    server = HTTPServer(("0.0.0.0", 8080), ListingHandler)
    log.info("Listening on :8080")
    server.serve_forever()


if __name__ == "__main__":
    main()
