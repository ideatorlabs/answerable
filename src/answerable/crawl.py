"""Site audit: robots.txt and the AI-crawler matrix, sitemaps, llms.txt, then each page and its JSON-LD.

The crawl is polite: it obeys robots.txt for its own ``Answerable`` token, fetches at most ``max_pages``
pages and waits ``delay`` seconds between requests. Anything it could not fetch or was not allowed to fetch
is listed under "could not verify" in the report, never silently skipped.
"""

from __future__ import annotations

import time
from datetime import date
from urllib.parse import urlsplit, urlunsplit

import httpx

from ._rules import CHECKED, METHOD_URL, RuleTable, make_finding
from .bots import check_bots
from .findings import Finding, Report
from .http import Fetched, fetch, make_client
from .llmstxt import check_fetched
from .page import PageFacts, check_page, facts_from_fetch
from .robots import RobotsTxt
from .schema import check_schema
from .sitemap import scan_sitemaps

CRAWLER_TOKEN = "Answerable"
RULES: RuleTable = {
    "site.duplicate-title": ("warning", METHOD_URL, CHECKED),
    "site.duplicate-description": ("warning", METHOD_URL, CHECKED),
    "site.canonical-offsite": (
        "warning",
        "https://developers.google.com/search/docs/crawling-indexing/consolidate-duplicate-urls",
        CHECKED,
    ),
}

_NOT_PAGES = tuple(
    f".{ext}"
    for ext in [
        "pdf",
        "jpg",
        "jpeg",
        "png",
        "gif",
        "webp",
        "avif",
        "svg",
        "ico",
        "zip",
        "gz",
        "css",
        "js",
        "json",
        "xml",
        "txt",
        "md",
        "mp3",
        "mp4",
        "webm",
        "woff",
        "woff2",
        "ttf",
        "csv",
        "xlsx",
        "docx",
        "pptx",
    ]
)


class _Pacer:
    """Fetch through one client, sleeping ``delay`` seconds between requests (never before the first)."""

    def __init__(self, client: httpx.Client, delay: float) -> None:
        self.client = client
        self.delay = max(0.0, delay)
        self.requests = 0

    def wait(self) -> None:
        if self.requests and self.delay:
            time.sleep(self.delay)
        self.requests += 1

    def get(self, url: str) -> Fetched:
        self.wait()
        return fetch(self.client, url)


def _normalize(url: str) -> str:
    """Strip the fragment and give an empty path a slash, so the same page is not fetched twice."""
    parts = urlsplit(url.strip())
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path or "/", parts.query, ""))


def _start(url: str) -> str:
    url = url.strip()
    if "://" not in url:
        url = "https://" + url
    if urlsplit(url).scheme not in ("http", "https"):
        raise ValueError(f"not an http(s) URL: {url}")
    return _normalize(url)


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def _looks_like_page(url: str) -> bool:
    path = urlsplit(url).path.lower()
    return not path.endswith(_NOT_PAGES)


def canonical_offsite(facts: PageFacts) -> list[Finding]:
    """A single canonical link that points at another host (the page hands its ranking to that host)."""
    if len(set(facts.canonicals)) != 1 or not facts.is_html:
        return []
    canonical = facts.canonicals[0]
    page_host = urlsplit(facts.final_url or facts.url).netloc.lower()
    if urlsplit(canonical).netloc.lower() in ("", page_host):
        return []
    return [
        make_finding(
            RULES,
            "site.canonical-offsite",
            "The canonical link points to another site; search engines may index that URL instead.",
            url=facts.url,
            evidence=f"canonical {canonical}",
            fix="Point the canonical at this page unless the other site really is the original.",
        )
    ]


def _robots_for(pacer: _Pacer, origin: str) -> RobotsTxt:
    robots_url = f"{origin}/robots.txt"
    robots = RobotsTxt.from_fetch(pacer.get(robots_url))
    robots.url = robots_url
    return robots


def _page_findings(facts: PageFacts) -> list[Finding]:
    findings = check_page(facts)
    if facts.is_html and facts.status < 400:
        findings += check_schema(facts)
        findings += canonical_offsite(facts)
    return findings


def audit_page(url: str, *, client: httpx.Client | None = None, respect_robots: bool = True) -> Report:
    """Check one URL: page facts, JSON-LD and canonical. Obeys robots.txt for ``Answerable`` by default."""
    url = _start(url)
    own = client is None
    client = client or make_client()
    report = Report(target=url, checks=["page", "schema"])
    try:
        pacer = _Pacer(client, 0.0)
        if respect_robots:
            robots = _robots_for(pacer, _origin(url))
            decision = robots.decide(CRAWLER_TOKEN, url)
            if not decision.allowed:
                report.could_not_verify(
                    f"{url}: robots.txt disallows the Answerable crawler ({decision.explain()})"
                )
                return report
        facts = facts_from_fetch(pacer.get(url), url)
        if facts.error:
            report.could_not_verify(f"{url}: could not fetch ({facts.error})")
            return report
        report.add(_page_findings(facts))
        return report
    finally:
        if own:
            client.close()


def audit_site(
    start_url: str,
    *,
    client: httpx.Client | None = None,
    max_pages: int = 50,
    delay: float = 0.5,
    check_links: bool = False,
    today: date | None = None,
) -> Report:
    """Audit a site from its home page. See the module docstring for what is checked and how politely."""
    start = _start(start_url)
    origin = _origin(start)
    host = urlsplit(start).netloc
    own = client is None
    client = client or make_client()
    report = Report(
        target=start, checks=["robots.txt", "ai-crawlers", "sitemap", "llms.txt", "pages", "schema"]
    )
    try:
        pacer = _Pacer(client, delay)
        robots = _robots_for(pacer, origin)
        report.add(check_bots(robots, url=robots.url))
        if robots.mode == "disallow-all":
            report.could_not_verify(
                "sitemap, llms.txt and pages: robots.txt is unreachable, so Answerable treats the whole "
                "site as disallowed and did not crawl it"
            )
            return report

        def allowed(url: str) -> bool:
            return robots.allowed(CRAWLER_TOKEN, url)

        pacer.wait()
        scan = scan_sitemaps(client, origin, robots.sitemaps, today=today, delay=delay, allowed=allowed)
        report.add(scan.findings)
        for item in scan.unverified:
            report.could_not_verify(item)

        llms_url = f"{origin}/llms.txt"
        if allowed(llms_url):
            findings, unverified, _ = check_fetched(
                pacer.get(llms_url), client=client, check_links_too=check_links, delay=delay
            )
            report.add(findings)
            for item in unverified:
                report.could_not_verify(item)
        else:
            report.could_not_verify(f"{llms_url}: robots.txt disallows the Answerable crawler")

        _crawl_pages(report, pacer, start, host, scan.urls, max_pages, robots)
        return report
    finally:
        if own:
            client.close()


def _crawl_pages(
    report: Report,
    pacer: _Pacer,
    start: str,
    host: str,
    sitemap_urls: list[str],
    max_pages: int,
    robots: RobotsTxt,
) -> None:
    follow_links = not sitemap_urls
    queue = [start] + [_normalize(u) for u in sitemap_urls]
    seen: set[str] = set()
    pages: list[PageFacts] = []
    fetched = 0
    while queue and fetched < max_pages:
        url = _normalize(queue.pop(0))
        if url in seen or urlsplit(url).netloc != host:
            continue
        seen.add(url)
        decision = robots.decide(CRAWLER_TOKEN, url)
        if not decision.allowed:
            report.could_not_verify(
                f"{url}: robots.txt disallows the Answerable crawler ({decision.explain()})"
            )
            continue
        fetched += 1
        facts = facts_from_fetch(pacer.get(url), url)
        if facts.error:
            report.could_not_verify(f"{url}: could not fetch ({facts.error})")
            continue
        pages.append(facts)
        report.add(_page_findings(facts))
        if follow_links and facts.is_html:
            for link in facts.links:
                link = _normalize(link)
                if urlsplit(link).netloc == host and link not in seen and _looks_like_page(link):
                    queue.append(link)
    left = list(
        dict.fromkeys(
            u for u in (_normalize(q) for q in queue) if u not in seen and urlsplit(u).netloc == host
        )
    )
    if left:
        report.could_not_verify(
            f"{len(left)} more page(s) not fetched (max pages {max_pages}), e.g. {left[0]}"
        )
    report.add(_duplicates(pages))
    _collapse_repeats(report)


#: An info-level page rule seen on more pages than this is reported once for the site, with examples.
COLLAPSE_AFTER = 5


def _collapse_repeats(report: Report, limit: int = COLLAPSE_AFTER) -> None:
    """Errors and warnings stay per page. Repeated info notes become one finding with a count and examples."""
    groups: dict[str, list[Finding]] = {}
    for finding in report.findings:
        if finding.severity == "info" and finding.rule.startswith("page."):
            groups.setdefault(finding.rule, []).append(finding)
    for rule, items in groups.items():
        if len(items) <= limit:
            continue
        first = items[0]
        examples = ", ".join(f.url for f in items[:3])
        summary = Finding(
            rule=rule,
            severity="info",
            message=f"{len(items)} pages: {first.message}",
            url=first.url,
            evidence=f"e.g. {examples}",
            source=first.source,
            checked=first.checked,
            fix=first.fix,
        )
        report.findings = [f for f in report.findings if f.rule != rule or f.severity != "info"]
        report.findings.append(summary)


def _duplicates(pages: list[PageFacts]) -> list[Finding]:
    out: list[Finding] = []
    live = [p for p in pages if p.is_html and p.status < 400]
    for rule, label, getter in (
        ("site.duplicate-title", "title", lambda p: p.title),
        ("site.duplicate-description", "meta description", lambda p: p.meta_description),
    ):
        groups: dict[str, list[str]] = {}
        for page in live:
            value = getter(page)
            if value:
                groups.setdefault(value, []).append(page.url)
        for value, urls in groups.items():
            if len(urls) > 1:
                out.append(
                    make_finding(
                        RULES,
                        rule,
                        f"{len(urls)} pages share the same {label}.",
                        url=urls[0],
                        evidence=f"'{value}' on " + ", ".join(urls[:5]),
                        fix=f"Give each page its own {label} that says what is different about it.",
                    )
                )
    return out
