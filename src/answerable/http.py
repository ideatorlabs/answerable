"""One polite HTTP client for every check: clear user agent, timeouts, redirects, size-capped bodies.

Tests and embedders pass their own ``httpx.Client`` (for example with ``httpx.MockTransport``); nothing in
Answerable opens a connection that the caller did not allow.
"""

from __future__ import annotations

from dataclasses import dataclass

import httpx

from ._version import __version__

USER_AGENT = f"Answerable/{__version__} (+https://github.com/ideatorlabs/answerable)"
ACCEPT = "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.5"
MAX_BODY = 5 * 1024 * 1024  # 5 MiB: enough for any HTML page or sitemap we parse


@dataclass(frozen=True)
class Fetched:
    url: str  # final URL after redirects
    status: int
    headers: dict[str, str]
    text: str
    redirects: int = 0
    error: str = ""

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300 and not self.error


def make_client(timeout: float = 15.0, user_agent: str = USER_AGENT) -> httpx.Client:
    return httpx.Client(
        timeout=timeout,
        follow_redirects=True,
        max_redirects=5,
        headers={"User-Agent": user_agent, "Accept": ACCEPT},
    )


def fetch(client: httpx.Client, url: str, *, max_body: int = MAX_BODY) -> Fetched:
    """GET ``url``. Network failures come back as ``status=0`` with ``error`` set; this never raises."""
    try:
        with client.stream("GET", url) as response:
            chunks: list[bytes] = []
            size = 0
            for chunk in response.iter_bytes():
                size += len(chunk)
                if size > max_body:
                    chunks.append(chunk[: max(0, max_body - (size - len(chunk)))])
                    break
                chunks.append(chunk)
            body = b"".join(chunks)
            encoding = response.encoding or "utf-8"
            return Fetched(
                url=str(response.url),
                status=response.status_code,
                headers={k.lower(): v for k, v in response.headers.items()},
                text=body.decode(encoding, errors="replace"),
                redirects=len(response.history),
            )
    except httpx.HTTPError as exc:
        return Fetched(url=url, status=0, headers={}, text="", error=f"{type(exc).__name__}: {exc}")
