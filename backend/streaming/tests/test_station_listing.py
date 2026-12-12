"""station_listing: live.radiocrestin.ro's list of live streams, and the page
for any other address there. A station without a live-streaming pod (disabled,
private, live transcoding off) has no ingress of its own, so its /<slug>/ lands
here: a page that says so and leads to the list, not Python's "Error response"."""

import os
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import HTTPServer
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import station_listing as listing  # noqa: E402

STATIONS = [
    {"slug": "radio-unu", "title": "Radio Unu & Doi", "transcode_enabled": True},
    {"slug": "radio-off", "title": "Radio Off", "transcode_enabled": False},
]


class ListingServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), listing.ListingHandler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        response = mock.Mock(json=lambda: {"data": {"stations": STATIONS}})
        with mock.patch.object(listing.requests, "post", return_value=response):
            listing.fetch_stations()

    def get(self, path):
        try:
            with urllib.request.urlopen(self.base + path, timeout=5) as found:
                return found.status, found.read().decode()
        except urllib.error.HTTPError as error:
            return error.code, error.read().decode()

    def test_the_list_names_the_transcoded_stations_and_their_playlists(self):
        status, page = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn("(1 stations)", page)
        self.assertIn("Radio Unu &amp; Doi", page)
        self.assertNotIn("radio-off", page)
        for playlist in ("aac/index.m3u8", "master.m3u8", "index.m3u8"):
            self.assertIn(f"https://live.radiocrestin.ro/radio-unu/{playlist}", page)
        self.assertNotIn("opus", page)  # removed with DASH: every link was a 404

    def test_the_list_ignores_a_query_string(self):
        self.assertEqual(self.get("/?utm_source=x")[0], 200)

    def test_a_station_without_a_pod_gets_a_page_that_says_so(self):
        for path in ("/radio-speranta/", "/radio-speranta/index.m3u8", "/hls/radio-speranta/index.m3u8"):
            with self.subTest(path=path):
                status, page = self.get(path)
                self.assertEqual(status, 404)
                self.assertIn("No live stream for <code>radio-speranta</code>", page)
                self.assertIn('<a href="/">All live streams</a>', page)
                self.assertNotIn("Error response", page)

    def test_the_page_escapes_the_address(self):
        status, page = self.get("/%3Cscript%3E/")
        self.assertEqual(status, 404)
        self.assertNotIn("<script>", page)

    def test_health(self):
        self.assertEqual(self.get("/health"), (200, "ok"))


class FirstSegmentTests(unittest.TestCase):
    def test_the_slug_of_an_address(self):
        self.assertEqual(listing.first_segment("/radio-x/index.m3u8?y=1"), "radio-x")
        self.assertEqual(listing.first_segment("/hls/radio-x/"), "radio-x")
        self.assertEqual(listing.first_segment("/"), "")


if __name__ == "__main__":
    unittest.main()
