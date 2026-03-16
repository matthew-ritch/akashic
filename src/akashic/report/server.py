"""Simple HTTP server for serving the HTML report."""

from __future__ import annotations

import http.server
import os
from pathlib import Path


def serve_report(scan_dir: Path, port: int = 4040) -> None:
    """Serve the scan directory on localhost, blocking until interrupted."""

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(scan_dir), **kwargs)

        def do_GET(self):
            if self.path in ("/", "/report"):
                self.path = "/report.html"
            elif self.path == "/diff":
                self.path = "/diff_report.html"
            return super().do_GET()

        def log_message(self, format, *args):
            # Suppress default access logs
            pass

    server = http.server.HTTPServer(("0.0.0.0", port), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
