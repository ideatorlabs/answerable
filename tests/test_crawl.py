from __future__ import annotations

from datetime import date

import httpx
import pytest

import answerable.crawl as crawl
from answerable.crawl import RULES, audit_page, audit_site

ORIGIN = "https://www.example.com"


def page(title: str, links: list[str] = (), description: str = "About this page.", extra: str = "") -> str:  # type: ignore[assignment]
    anchors = "".join(f'<a href="{href}">{href}</a>' for href in links)
    return (
        f'<!doctype html><html lang="en"><head><title>{title}</title>'
        f'<meta name="description" content="{description}">{extra}</head>'
        f"<body><h1>{title}</h1><p>Short answer.</p>{anchors}</body></html>"
    )


def mock(
    routes: dict[str, tuple[int, str] | tuple[int, str, str]], seen: list[str] | None = None
) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if seen is not None:
            seen.append(url)
        if url not in routes:
            return httpx.Response(404, text="not found", headers={"content-type": "text/plain"})
        status, body, *rest = routes[url]
        content_type = (
            rest[0] if rest else ("text/html" if body.lstrip().startswith("<!doctype") else "text/plain")
        )
        return httpx.Response(status, text=body, headers={"content-type": content_type})

    return httpx.Client(transport=httpx.MockTransport(handler))


SITEMAP = f"""<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>{ORIGIN}/</loc></url><url><loc>{ORIGIN}/a</loc></url><url><loc>{ORIGIN}/b</loc></url>
<url><loc>{ORIGIN}/private/c</loc></url><url><loc>{ORIGIN}/gone</loc></url><url><loc>https://other.example.net/x</loc></url>
</urlset>"""

ROUTES: dict[str, tuple[int, str] | tuple[int, str, str]] = {
    f"{ORIGIN}/robots.txt": (200, f"User-agent: *\nDisallow: /private/\n\nSitemap: {ORIGIN}/sitemap.xml\n"),
    f"{ORIGIN}/sitemap.xml": (200, SITEMAP, "application/xml"),
    f"{ORIGIN}/llms.txt": (
        200,
        "# Example Co\n\n> Guides.\n\n## Pages\n\n- [Home](https://www.example.com/)\n",
    ),
    f"{ORIGIN}/": (200, page("Example Co home page")),
    f"{ORIGIN}/a": (200, page("Same title on two", description="Same text.")),
    f"{ORIGIN}/b": (
        200,
        page(
            "Same title on two",
            description="Same text.",
            extra='<link rel="canonical" href="https://other.example.net/b">',
        ),
    ),
    f"{ORIGIN}/gone": (410, "gone"),
}


def rules(report: crawl.Report) -> list[str]:
    return sorted(f.rule for f in report.findings)


def test_audit_site_from_sitemap() -> None:
    seen: list[str] = []
    with mock(ROUTES, seen) as client:
        report = audit_site(ORIGIN, client=client, delay=0, today=date(2026, 12, 4))
    assert report.target == f"{ORIGIN}/"
    assert report.checks == ["robots.txt", "ai-crawlers", "sitemap", "llms.txt", "pages", "schema"]
    found = rules(report)
    for rule in (
        "site.duplicate-title",
        "site.duplicate-description",
        "site.canonical-offsite",
        "page.status",
        "sitemap.off-host",
        "robots.bot-unverified",
    ):
        assert rule in found, rule
    status = next(f for f in report.findings if f.rule == "page.status")
    assert status.url == f"{ORIGIN}/gone" and status.severity == "error"
    duplicate = next(f for f in report.findings if f.rule == "site.duplicate-title")
    assert duplicate.evidence == f"'Same title on two' on {ORIGIN}/a, {ORIGIN}/b"
    assert report.unverified == [
        f"{ORIGIN}/private/c: robots.txt disallows the Answerable crawler "
        '(line 2 "Disallow: /private/" (User-agent: *))'
    ]
    # never fetched: the disallowed page and the other host
    assert f"{ORIGIN}/private/c" not in seen and "https://other.example.net/x" not in seen
    assert seen.count(f"{ORIGIN}/") == 1


def test_max_pages_and_delay(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr(crawl.time, "sleep", sleeps.append)
    with mock(ROUTES) as client:
        report = audit_site(f"{ORIGIN}/", client=client, max_pages=2, delay=0.25)
    assert any(u.startswith("3 more page(s) not fetched (max pages 2)") for u in report.unverified)
    assert sleeps and set(sleeps) == {0.25}


def test_link_following_without_sitemap() -> None:
    routes: dict[str, tuple[int, str] | tuple[int, str, str]] = {
        f"{ORIGIN}/robots.txt": (404, ""),
        f"{ORIGIN}/": (
            200,
            page("Home page title", ["/one", "/two#part", "/file.pdf", "https://elsewhere.example.org/"]),
        ),
        f"{ORIGIN}/one": (200, page("Page one title", ["/", "/three"])),
        f"{ORIGIN}/two": (200, page("Page two title")),
        f"{ORIGIN}/three": (200, page("Page three title")),
    }
    seen: list[str] = []
    with mock(routes, seen) as client:
        report = audit_site("www.example.com", client=client, delay=0)
    assert "robots.missing" in rules(report)
    assert "sitemap.missing" in rules(report)
    assert "llmstxt.missing" in rules(report)
    pages = [u for u in seen if u.rsplit("/", 1)[-1] in ("", "one", "two", "three")]
    assert pages == [f"{ORIGIN}/", f"{ORIGIN}/one", f"{ORIGIN}/two", f"{ORIGIN}/three"]
    assert f"{ORIGIN}/file.pdf" not in seen and "https://elsewhere.example.org/" not in seen


def test_unreachable_robots_stops_the_crawl() -> None:
    seen: list[str] = []
    with mock({f"{ORIGIN}/robots.txt": (503, "")}, seen) as client:
        report = audit_site(ORIGIN, client=client, delay=0)
    assert rules(report) == ["robots.bot-unverified", "robots.unreachable"]
    assert seen == [f"{ORIGIN}/robots.txt"]
    assert "did not crawl it" in report.unverified[0]
    assert report.exit_code("error") == 1


def test_llms_disallowed_and_fetch_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/robots.txt"):
            return httpx.Response(200, text="User-agent: Answerable\nDisallow: /llms.txt\n")
        if url == f"{ORIGIN}/":
            return httpx.Response(200, html=page("Home page title", ["/down"]))
        raise httpx.ConnectError("refused", request=request)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        report = audit_site(ORIGIN, client=client, delay=0)
    assert f"{ORIGIN}/llms.txt: robots.txt disallows the Answerable crawler" in report.unverified
    assert any(u.startswith(f"{ORIGIN}/down: could not fetch (ConnectError") for u in report.unverified)
    assert any(
        u.startswith("sitemap https://www.example.com/sitemap.xml: could not fetch")
        for u in report.unverified
    )


def test_check_links_passes_through() -> None:
    routes = dict(ROUTES)
    routes[f"{ORIGIN}/llms.txt"] = (
        200,
        "# Example Co\n\n> Guides.\n\n## Pages\n\n- [Gone](https://www.example.com/nope)\n",
    )
    with mock(routes) as client:
        report = audit_site(ORIGIN, client=client, delay=0, check_links=True, max_pages=1)
    assert "llmstxt.broken-link" in rules(report)


def test_audit_page() -> None:
    with mock(ROUTES) as client:
        report = audit_page(f"{ORIGIN}/b", client=client)
        assert report.checks == ["page", "schema"]
        assert "site.canonical-offsite" in rules(report)
        blocked = audit_page(f"{ORIGIN}/private/c", client=client)
        assert blocked.findings == [] and "disallows the Answerable crawler" in blocked.unverified[0]
        no_robots = audit_page(f"{ORIGIN}/private/c", client=client, respect_robots=False)
        assert rules(no_robots) == ["page.status"]

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with httpx.Client(transport=httpx.MockTransport(boom)) as client:
        report = audit_page(f"{ORIGIN}/x", client=client, respect_robots=False)
    assert report.findings == [] and "could not fetch" in report.unverified[0]


def test_own_client_is_created_and_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    made: list[httpx.Client] = []

    def factory() -> httpx.Client:
        made.append(mock(ROUTES))
        return made[-1]

    monkeypatch.setattr(crawl, "make_client", factory)
    audit_site(ORIGIN, delay=0, max_pages=1)
    audit_page(f"{ORIGIN}/a")
    assert len(made) == 2 and all(c.is_closed for c in made)


def test_bad_start_url() -> None:
    with pytest.raises(ValueError):
        audit_site("ftp://www.example.com/")


def test_rules_table() -> None:
    for severity, source, checked in RULES.values():
        assert (
            severity in ("error", "warning", "info")
            and source.startswith("https://")
            and checked == "2026-12-04"
        )


def test_repeated_info_notes_collapse_into_one_site_finding() -> None:
    urls = [f"{ORIGIN}/p{i}" for i in range(8)]
    sitemap = (
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(f"<url><loc>{u}</loc></url>" for u in urls)
        + "</urlset>"
    )
    routes: dict[str, tuple[int, str] | tuple[int, str, str]] = {
        f"{ORIGIN}/robots.txt": (200, f"User-agent: *\nAllow: /\n\nSitemap: {ORIGIN}/sitemap.xml\n"),
        f"{ORIGIN}/sitemap.xml": (200, sitemap, "application/xml"),
        f"{ORIGIN}/": (200, page("Home of Example Co")),
    }
    for i, u in enumerate(urls):
        routes[u] = (200, page(f"Page number {i} of Example Co", description=f"Page {i}."))
    with mock(routes) as client:
        report = audit_site(ORIGIN, client=client, delay=0, max_pages=20)
    alt = [f for f in report.findings if f.rule == "page.markdown-alternate"]
    assert len(alt) == 1
    assert alt[0].message.startswith("9 pages: ")
    assert alt[0].evidence.startswith("e.g. ")
    # errors and warnings are never collapsed
    assert all(f.severity == "info" for f in alt)
