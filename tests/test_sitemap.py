from __future__ import annotations

import gzip
from datetime import date

import httpx
import pytest

from answerable.findings import Finding
from answerable.sitemap import RULES, parse_lastmod, parse_sitemap, scan_sitemaps

NS = 'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"'
TODAY = date(2026, 12, 4)
Routes = dict[str, tuple[int, bytes] | tuple[int, bytes, str]]


def urlset(*entries: tuple[str, str | None]) -> bytes:
    rows = "".join(
        f"<url><loc>{loc}</loc>{f'<lastmod>{lastmod}</lastmod>' if lastmod else ''}</url>"
        for loc, lastmod in entries
    )
    return f'<?xml version="1.0" encoding="UTF-8"?><urlset {NS}>{rows}</urlset>'.encode()


def index(*locs: str) -> bytes:
    rows = "".join(f"<sitemap><loc>{loc}</loc></sitemap>" for loc in locs)
    return f"<sitemapindex {NS}>{rows}</sitemapindex>".encode()


def client(routes: Routes) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) not in routes:
            return httpx.Response(404, text="not found")
        status, body, *rest = routes[str(request.url)]
        return httpx.Response(
            status, content=body, headers={"content-type": rest[0] if rest else "application/xml"}
        )

    return httpx.Client(transport=httpx.MockTransport(handler))


def rules(findings: list[Finding]) -> list[str]:
    return sorted(f.rule for f in findings)


def test_parse_urlset_and_index() -> None:
    sitemap = parse_sitemap(
        urlset(("https://a.example/", "2026-11-01"), ("https://a.example/b", None)), "s.xml"
    )
    assert sitemap.kind == "urlset" and sitemap.error == ""
    assert [(u.loc, u.lastmod, u.sitemap) for u in sitemap.urls] == [
        ("https://a.example/", "2026-11-01", "s.xml"),
        ("https://a.example/b", None, "s.xml"),
    ]
    sitemap = parse_sitemap(index("https://a.example/one.xml", "https://a.example/two.xml.gz").decode())
    assert sitemap.kind == "sitemapindex"
    assert sitemap.children == ["https://a.example/one.xml", "https://a.example/two.xml.gz"]


def test_parse_ignores_other_elements_and_namespaces() -> None:
    body = (
        f'<urlset {NS} xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">'
        "<url><loc> https://a.example/x </loc><image:image><image:loc>https://a.example/i.png</image:loc>"
        "</image:image><lastmod></lastmod></url><url><lastmod>2026-01-01</lastmod></url><note/></urlset>"
    )
    sitemap = parse_sitemap(body)
    assert [(u.loc, u.lastmod) for u in sitemap.urls] == [("https://a.example/x", None)]
    assert (
        parse_sitemap(
            f"<sitemapindex {NS}><sitemap><lastmod>x</lastmod></sitemap><x/></sitemapindex>"
        ).children
        == []
    )


def test_parse_gzip() -> None:
    sitemap = parse_sitemap(gzip.compress(urlset(("https://a.example/", None))))
    assert [u.loc for u in sitemap.urls] == ["https://a.example/"]
    assert "decompress" in parse_sitemap(b"\x1f\x8bnot really gzip").error


@pytest.mark.parametrize(
    ("body", "error"),
    [
        (b"<urlset><url>", "not well-formed"),
        (b"<html><body>Not found</body></html>", "the root element is <html>"),
        (b'<!DOCTYPE x [<!ENTITY a "aaaa">]><urlset/>', "DOCTYPE or ENTITY"),
    ],
)
def test_parse_errors(body: bytes, error: str) -> None:
    assert error in parse_sitemap(body).error


def test_size_caps(monkeypatch: pytest.MonkeyPatch) -> None:
    import answerable.sitemap as module

    monkeypatch.setattr(module, "MAX_UNCOMPRESSED", 100)
    assert (
        "larger than 50 MB"
        in parse_sitemap(urlset(*[(f"https://a.example/{i}", None) for i in range(10)])).error
    )
    assert "larger than 50 MB" in parse_sitemap(gzip.compress(b"x" * 500)).error


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2026", date(2026, 1, 1)),
        ("2026-11", date(2026, 11, 1)),
        ("2026-11-20", date(2026, 11, 20)),
        ("2026-11-20T23:30:00Z", date(2026, 11, 20)),
        ("2026-11-20T23:30:00-05:00", date(2026, 11, 21)),
        ("2026-11-20T10:00:00", date(2026, 11, 20)),
        ("20 Nov 2026", None),
        ("2026-13-01", None),
    ],
)
def test_parse_lastmod(value: str, expected: date | None) -> None:
    assert parse_lastmod(value) == expected


def test_scan_follows_index_and_reports_problems() -> None:
    routes: Routes = {
        "https://a.example/sitemap_index.xml": (200, index("/pages.xml.gz", "https://a.example/posts.xml")),
        "https://a.example/pages.xml.gz": (
            200,
            gzip.compress(urlset(("https://a.example/", "2026-12-04"), ("https://b.example/x", None))),
            "application/x-gzip",
        ),
        "https://a.example/posts.xml": (
            200,
            urlset(
                ("https://a.example/p1", "2099-01-01"),
                ("https://a.example/p2", "soon"),
                ("https://a.example/", None),
            ),
        ),
    }
    with client(routes) as c:
        scan = scan_sitemaps(c, "https://a.example/", ["https://a.example/sitemap_index.xml"], today=TODAY)
    assert scan.sitemaps == [
        "https://a.example/sitemap_index.xml",
        "https://a.example/pages.xml.gz",
        "https://a.example/posts.xml",
    ]
    assert scan.urls == [
        "https://a.example/",
        "https://b.example/x",
        "https://a.example/p1",
        "https://a.example/p2",
    ]
    assert rules(scan.findings) == ["sitemap.lastmod-future", "sitemap.lastmod-invalid", "sitemap.off-host"]
    by_rule = {f.rule: f for f in scan.findings}
    assert by_rule["sitemap.off-host"].evidence == "https://b.example/x"
    assert by_rule["sitemap.off-host"].url == "https://a.example/pages.xml.gz"
    assert by_rule["sitemap.lastmod-future"].evidence == "https://a.example/p1 lastmod 2099-01-01"
    assert scan.unverified == []


def test_default_sitemap_missing_is_info() -> None:
    with client({}) as c:
        scan = scan_sitemaps(c, "https://a.example/", [], today=TODAY)
    assert rules(scan.findings) == ["sitemap.missing"]
    assert scan.findings[0].severity == "info"
    soft_404: Routes = {"https://a.example/sitemap.xml": (200, b"<html>home</html>", "text/html")}
    with client(soft_404) as c:
        scan = scan_sitemaps(c, "https://a.example/", None, today=TODAY)
    assert rules(scan.findings) == ["sitemap.missing"] and "HTML" in scan.findings[0].evidence


def test_declared_sitemap_errors() -> None:
    routes: Routes = {
        "https://a.example/broken.xml": (200, b"<urlset>"),
        "https://a.example/down.xml": (500, b""),
    }
    with client(routes) as c:
        scan = scan_sitemaps(
            c, "https://a.example/", ["/broken.xml", "/down.xml", "/gone.xml", "/broken.xml"], today=TODAY
        )
    assert rules(scan.findings) == ["sitemap.http-status", "sitemap.http-status", "sitemap.parse-error"]
    assert {f.severity for f in scan.findings} == {"error"}
    assert scan.urls == []


def test_limits_robots_and_network_errors() -> None:
    routes: Routes = {
        "https://a.example/i.xml": (200, index("/a.xml", "/b.xml", "/private/c.xml")),
        "https://a.example/a.xml": (200, urlset(*[(f"https://a.example/{i}", None) for i in range(3)])),
    }
    with client(routes) as c:
        scan = scan_sitemaps(
            c,
            "https://a.example/",
            ["/i.xml"],
            max_sitemaps=2,
            today=TODAY,
            delay=0.001,
            allowed=lambda url: "/private/" not in url,
        )
    assert scan.urls == ["https://a.example/0", "https://a.example/1", "https://a.example/2"]
    assert any("limit of 2" in u for u in scan.unverified)

    with client(routes) as c:
        scan = scan_sitemaps(c, "https://a.example/", ["/i.xml"], allowed=lambda url: "/private/" not in url)
    assert any("disallows the Answerable crawler" in u for u in scan.unverified)

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with httpx.Client(transport=httpx.MockTransport(boom)) as c:
        scan = scan_sitemaps(c, "https://a.example/", None)
    assert scan.findings == [] and "could not fetch" in scan.unverified[0]


def test_too_many_urls(monkeypatch: pytest.MonkeyPatch) -> None:
    import answerable.sitemap as module

    monkeypatch.setattr(module, "MAX_URLS_PER_FILE", 2)
    routes: Routes = {
        "https://a.example/sitemap.xml": (200, urlset(*[(f"https://a.example/{i}", None) for i in range(3)]))
    }
    with client(routes) as c:
        scan = scan_sitemaps(c, "https://a.example/", None, today=TODAY)
    assert rules(scan.findings) == ["sitemap.too-large"]


def test_download_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    import answerable.sitemap as module

    monkeypatch.setattr(module, "MAX_DOWNLOAD", 10)
    routes: Routes = {"https://a.example/sitemap.xml": (200, urlset(("https://a.example/", None)))}
    with client(routes) as c:
        scan = scan_sitemaps(c, "https://a.example/", None, today=TODAY)
    assert rules(scan.findings) == ["sitemap.parse-error"]


def test_rules_table() -> None:
    for severity, source, checked in RULES.values():
        assert (
            severity in ("error", "warning", "info")
            and source.startswith("https://")
            and checked == "2026-12-04"
        )
