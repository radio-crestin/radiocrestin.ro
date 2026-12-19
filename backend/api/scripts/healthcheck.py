"""Exits 0 when this container's Django answers /health/ with 200: Docker's HEALTHCHECK, compose and run-server.sh.

Python instead of curl, so the image needs no curl. Proxies are ignored: the pods set an egress proxy for the
internet, and this request stays inside the container.
"""

import sys
import urllib.request

URL = "http://localhost:8080/health/"

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
try:
    with opener.open(URL, timeout=3) as response:
        sys.exit(0 if response.status == 200 else 1)
except Exception:  # refused, timed out, or an error status
    sys.exit(1)
