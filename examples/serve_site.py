"""Serve the example site in ``examples/site`` on 127.0.0.1, so ``answerable audit`` has a real site to read.

    python examples/serve_site.py                # serves http://127.0.0.1:8000/
    answerable audit http://127.0.0.1:8000/ --delay 0

The example files use ``https://www.example.com`` for their own links; the server rewrites that origin to its
own address in every text response, so the sitemap, canonicals and llms.txt point back at the local copy.
"""

from __future__ import annotations

import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

SITE = Path(__file__).resolve().parent / "site"
EXAMPLE_ORIGIN = b"https://www.example.com"
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".xml": "application/xml",
}


class SiteHandler(BaseHTTPRequestHandler):
    root = SITE

    def do_GET(self) -> None:  # noqa: N802 - the name http.server expects
        path = unquote(urlsplit(self.path).path)
        if path.endswith("/"):
            path += "index.html"
        target = (self.root / path.lstrip("/")).resolve()
        if self.root not in target.parents or not target.is_file():
            self._send(404, b"Not found\n", "text/plain; charset=utf-8")
            return
        content_type = TYPES.get(target.suffix, "application/octet-stream")
        body = target.read_bytes()
        port = self.server.server_port  # type: ignore[attr-defined]  # set by HTTPServer
        body = body.replace(EXAMPLE_ORIGIN, f"http://127.0.0.1:{port}".encode())
        self._send(200, body, content_type)

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - signature from the base class
        return


def make_server(port: int = 0) -> ThreadingHTTPServer:
    """A server for the example site on 127.0.0.1 (port 0 picks a free port). Call ``serve_forever``."""
    return ThreadingHTTPServer(("127.0.0.1", port), SiteHandler)


if __name__ == "__main__":
    server = make_server(int(sys.argv[1]) if len(sys.argv) > 1 else 8000)
    print(f"Serving {SITE} at http://127.0.0.1:{server.server_address[1]}/ (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()
