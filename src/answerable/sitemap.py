"""XML sitemaps and sitemap indexes (https://www.sitemaps.org/protocol.html), plain or gzip-compressed.

Parsing uses ``xml.etree`` with two guards: documents with a DTD or entity declarations are refused (no entity
expansion), and the uncompressed size is capped at the protocol's 50 MB.
"""

from __future__ import annotations

import gzip
import io
import re
import time
import zlib
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

import httpx

from ._rules import CHECKED, RuleTable, make_finding
from .findings import Finding

SPEC_URL = "https://www.sitemaps.org/protocol.html"
RULES: RuleTable = {
    "sitemap.missing": (
        "info",
        "https://developers.google.com/search/docs/crawling-indexing/sitemaps/overview",
        CHECKED,
    ),
    "sitemap.http-status": ("error", SPEC_URL, CHECKED),
    "sitemap.parse-error": ("error", SPEC_URL, CHECKED),
    "sitemap.off-host": ("warning", SPEC_URL, CHECKED),
    "sitemap.lastmod-future": ("warning", SPEC_URL, CHECKED),
    "sitemap.lastmod-invalid": ("warning", SPEC_URL, CHECKED),
    "sitemap.too-large": ("warning", SPEC_URL, CHECKED),
}

MAX_URLS_PER_FILE = 50_000
MAX_UNCOMPRESSED = 50 * 1024 * 1024  # the protocol's limit per sitemap file
MAX_DOWNLOAD = 10 * 1024 * 1024
_DTD = re.compile(rb"<!\s*(DOCTYPE|ENTITY)", re.IGNORECASE)


@dataclass(frozen=True)
class SitemapUrl:
    loc: str
    lastmod: str | None = None
    sitemap: str = ""


@dataclass
class Sitemap:
    url: str
    kind: str = ""  # "urlset" | "sitemapindex" | "" when unreadable
    urls: list[SitemapUrl] = field(default_factory=list)
    children: list[str] = field(default_factory=list)
    error: str = ""


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _gunzip(data: bytes) -> bytes:
    with gzip.GzipFile(fileobj=io.BytesIO(data)) as handle:
        out = handle.read(MAX_UNCOMPRESSED + 1)
    if len(out) > MAX_UNCOMPRESSED:
        raise ValueError("uncompressed sitemap is larger than 50 MB")
    return out


def parse_sitemap(data: bytes | str, url: str = "") -> Sitemap:
    """Parse one sitemap or sitemap index. Problems come back in ``Sitemap.error``; this never raises."""
    raw = data.encode("utf-8") if isinstance(data, str) else data
    result = Sitemap(url=url)
    try:
        if raw[:2] == b"\x1f\x8b":
            raw = _gunzip(raw)
    except (OSError, EOFError, ValueError, zlib.error) as exc:
        result.error = f"could not decompress: {exc}"
        return result
    if len(raw) > MAX_UNCOMPRESSED:
        result.error = "sitemap is larger than 50 MB"
        return result
    if _DTD.search(raw):
        result.error = "DOCTYPE or ENTITY declarations are not allowed in a sitemap"
        return result
    try:
        root = ElementTree.fromstring(raw)
    except ElementTree.ParseError as exc:
        result.error = f"not well-formed XML: {exc}"
        return result
    kind = _local(root.tag)
    if kind == "urlset":
        result.kind = kind
        for entry in root:
            if _local(entry.tag) != "url":
                continue
            loc = lastmod = None
            for child in entry:
                name = _local(child.tag)
                if name == "loc":
                    loc = (child.text or "").strip()
                elif name == "lastmod":
                    lastmod = (child.text or "").strip() or None
            if loc:
                result.urls.append(SitemapUrl(loc=loc, lastmod=lastmod, sitemap=url))
    elif kind == "sitemapindex":
        result.kind = kind
        for entry in root:
            if _local(entry.tag) != "sitemap":
                continue
            for child in entry:
                if _local(child.tag) == "loc" and (child.text or "").strip():
                    result.children.append((child.text or "").strip())
    else:
        result.error = f"the root element is <{kind}>, not <urlset> or <sitemapindex>"
    return result


def parse_lastmod(value: str) -> date | None:
    """W3C Datetime (YYYY, YYYY-MM, YYYY-MM-DD, or a full timestamp) to a date; None when unreadable."""
    text = value.strip()
    try:
        if re.fullmatch(r"\d{4}", text):
            return date(int(text), 1, 1)
        if re.fullmatch(r"\d{4}-\d{2}", text):
            return date(int(text[:4]), int(text[5:7]), 1)
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return date.fromisoformat(text)
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is not None:
        moment = moment.astimezone(timezone.utc)
    return moment.date()


@dataclass
class SitemapScan:
    urls: list[str] = field(default_factory=list)
    sitemaps: list[str] = field(default_factory=list)
    entries: list[SitemapUrl] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    unverified: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _Raw:
    url: str
    status: int
    content: bytes
    content_type: str = ""
    error: str = ""


def _fetch_bytes(client: httpx.Client, url: str) -> _Raw:
    """GET raw bytes (a .xml.gz sitemap may be served as binary); capped, never raises."""
    try:
        with client.stream("GET", url) as response:
            chunks: list[bytes] = []
            size = 0
            for chunk in response.iter_bytes():
                size += len(chunk)
                chunks.append(chunk)
                if size > MAX_DOWNLOAD:
                    break
            return _Raw(
                url=str(response.url),
                status=response.status_code,
                content=b"".join(chunks)[:MAX_DOWNLOAD],
                content_type=response.headers.get("content-type", ""),
            )
    except httpx.HTTPError as exc:
        return _Raw(url=url, status=0, content=b"", error=f"{type(exc).__name__}: {exc}")


def scan_sitemaps(
    client: httpx.Client,
    site_url: str,
    declared: list[str] | None = None,
    *,
    max_sitemaps: int = 20,
    today: date | None = None,
    delay: float = 0.0,
    allowed: Callable[[str], bool] | None = None,
) -> SitemapScan:
    """Read the sitemaps robots.txt declares (or ``/sitemap.xml`` if it declares none), following indexes."""
    parts = urlsplit(site_url)
    origin = f"{parts.scheme}://{parts.netloc}"
    host = parts.netloc.lower()
    today = today or datetime.now(timezone.utc).date()
    probing_default = not declared
    queue = list(declared or [f"{origin}/sitemap.xml"])
    scan = SitemapScan()
    seen: set[str] = set()
    fetched = 0

    def add(rule: str, message: str, url: str, evidence: str = "", fix: str = "") -> None:
        scan.findings.append(make_finding(RULES, rule, message, url=url, evidence=evidence, fix=fix))

    while queue:
        url = urljoin(origin + "/", queue.pop(0))
        if url in seen:
            continue
        seen.add(url)
        if fetched >= max_sitemaps:
            scan.unverified.append(f"sitemap {url}: not read (limit of {max_sitemaps} sitemap files)")
            continue
        if allowed is not None and not allowed(url):
            scan.unverified.append(f"sitemap {url}: robots.txt disallows the Answerable crawler")
            continue
        if fetched and delay:
            time.sleep(delay)
        fetched += 1
        got = _fetch_bytes(client, url)
        if got.status == 0:
            scan.unverified.append(f"sitemap {url}: could not fetch ({got.error})")
            continue
        is_html = "html" in got.content_type.lower()
        if probing_default and (got.status in (404, 410) or (got.status == 200 and is_html)):
            add(
                "sitemap.missing",
                "No sitemap found: robots.txt declares none and /sitemap.xml is not a sitemap.",
                url,
                f"HTTP {got.status}" + (", served an HTML page" if is_html else ""),
                "Publish /sitemap.xml listing your canonical pages and add a 'Sitemap:' line to robots.txt.",
            )
            continue
        if not 200 <= got.status < 300:
            add(
                "sitemap.http-status",
                f"The sitemap answers HTTP {got.status}.",
                url,
                f"HTTP {got.status}",
                "Serve the sitemap with 200, or remove the 'Sitemap:' line that points at it.",
            )
            continue
        sitemap = parse_sitemap(got.content, got.url)
        if sitemap.error:
            add(
                "sitemap.parse-error",
                "The sitemap could not be read.",
                url,
                sitemap.error,
                "Serve well-formed sitemap XML (urlset or sitemapindex).",
            )
            continue
        scan.sitemaps.append(url)
        queue.extend(urljoin(url, child) for child in sitemap.children)
        if len(sitemap.urls) > MAX_URLS_PER_FILE:
            add(
                "sitemap.too-large",
                f"The sitemap lists {len(sitemap.urls)} URLs; the limit is 50,000 per file.",
                url,
                fix="Split it into several sitemaps under a sitemap index.",
            )
        scan.entries.extend(sitemap.urls)

    off_host = [e for e in scan.entries if urlsplit(e.loc).netloc.lower() != host]
    if off_host:
        add(
            "sitemap.off-host",
            f"{len(off_host)} sitemap URL(s) are on another host; a sitemap may list only its own host.",
            off_host[0].sitemap,
            ", ".join(e.loc for e in off_host[:3]),
            "List only URLs on this host; give other hosts their own sitemap.",
        )
    future: list[SitemapUrl] = []
    invalid: list[SitemapUrl] = []
    for entry in scan.entries:
        if entry.lastmod is None:
            continue
        when = parse_lastmod(entry.lastmod)
        if when is None:
            invalid.append(entry)
        elif when > today + timedelta(days=1):
            future.append(entry)
    if future:
        add(
            "sitemap.lastmod-future",
            f"{len(future)} sitemap URL(s) have a lastmod date in the future.",
            future[0].sitemap,
            ", ".join(f"{e.loc} lastmod {e.lastmod}" for e in future[:3]),
            "Set lastmod to the date the page content last changed.",
        )
    if invalid:
        add(
            "sitemap.lastmod-invalid",
            f"{len(invalid)} sitemap URL(s) have a lastmod that is not a W3C date.",
            invalid[0].sitemap,
            ", ".join(f"{e.loc} lastmod {e.lastmod}" for e in invalid[:3]),
            "Write lastmod as YYYY-MM-DD or a full W3C timestamp.",
        )
    scan.urls = list(dict.fromkeys(e.loc for e in scan.entries))
    return scan
