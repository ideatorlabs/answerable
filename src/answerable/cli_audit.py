"""CLI commands for the site audit: ``audit``, ``page``, ``bots``, ``llms`` and ``robots``."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import llmstxt
from .bots import access_matrix, check_bots, load_registry
from .crawl import CRAWLER_TOKEN, audit_page, audit_site
from .findings import Report
from .http import fetch, make_client
from .page import fetch_page
from .robots import RobotsTxt
from .sitemap import scan_sitemaps


def register(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p = sub.add_parser(
        "audit",
        help="audit a site: robots.txt and AI crawlers, sitemap, llms.txt, pages and JSON-LD",
        description="Audit a site from its home page. Obeys robots.txt for the Answerable crawler.",
    )
    p.add_argument("url", help="home page, for example https://www.example.com/")
    p.add_argument("--max-pages", type=int, default=50, help="pages to fetch at most (default 50)")
    p.add_argument("--delay", type=float, default=0.5, help="seconds between requests (default 0.5)")
    p.add_argument("--check-links", action="store_true", help="also fetch every link listed in llms.txt")
    _output_flags(p)
    p.set_defaults(handler=_audit)

    p = sub.add_parser("page", help="check one page and its JSON-LD")
    p.add_argument("url")
    _output_flags(p)
    p.set_defaults(handler=_page)

    p = sub.add_parser("bots", help="show which AI crawlers a robots.txt allows (or --list the registry)")
    p.add_argument("target", nargs="?", help="site URL, robots.txt URL or a local robots.txt file")
    p.add_argument("--path", default="/", help="path to test (default /)")
    p.add_argument("--list", action="store_true", help="print the crawler registry with its sources")
    _output_flags(p)
    p.set_defaults(handler=_bots)

    llms = sub.add_parser("llms", help="check or generate llms.txt")
    llms_sub = llms.add_subparsers(dest="llms_command", required=True, metavar="<llms-command>")
    p = llms_sub.add_parser("check", help="validate an llms.txt (URL or file)")
    p.add_argument("target", help="site URL, llms.txt URL or a local file")
    p.add_argument("--check-links", action="store_true", help="fetch every linked URL")
    _output_flags(p)
    p.set_defaults(handler=_llms_check)
    p = llms_sub.add_parser("generate", help="write an llms.txt from a sitemap")
    p.add_argument("--from-sitemap", required=True, metavar="URL", help="sitemap URL (or the site URL)")
    p.add_argument("--name", required=True, help="site name for the H1")
    p.add_argument("--summary", required=True, help="one-paragraph summary for the blockquote")
    p.add_argument("--section", default="Pages", help="H2 section name for the pages (default Pages)")
    p.add_argument("--max-pages", type=int, default=50, help="pages to read at most (default 50)")
    p.add_argument("--delay", type=float, default=0.5, help="seconds between requests (default 0.5)")
    p.add_argument("--output", help="write to this file instead of stdout")
    p.set_defaults(handler=_llms_generate)

    robots = sub.add_parser("robots", help="robots.txt tools (RFC 9309)")
    robots_sub = robots.add_subparsers(dest="robots_command", required=True, metavar="<robots-command>")
    p = robots_sub.add_parser("test", help="may <token> fetch <path>? Exit 0 when allowed, 1 when blocked")
    p.add_argument("target", help="robots.txt file, robots.txt URL or site URL")
    p.add_argument("token", help="crawler product token, for example GPTBot")
    p.add_argument("path", help="path or URL to test, for example /private/page")
    p.add_argument("--format", choices=("text", "json"), default="text")
    p.set_defaults(handler=_robots_test)


def _output_flags(p: argparse.ArgumentParser) -> None:
    p.add_argument("--format", choices=("markdown", "json"), default="markdown")
    p.add_argument("--output", help="write to this file instead of stdout")
    p.add_argument(
        "--fail-on",
        choices=("error", "warning", "info", "never"),
        default="error",
        help="exit 1 when a finding at or above this severity exists (default error)",
    )


def _emit(text: str, output: str | None) -> None:
    if not text.endswith("\n"):
        text += "\n"
    if output:
        Path(output).write_text(text, encoding="utf-8")
        print(f"wrote {output}", file=sys.stderr)
    else:
        sys.stdout.write(text)


def _report_out(report: Report, args: argparse.Namespace) -> int:
    _emit(report.to_json() if args.format == "json" else report.to_markdown(), args.output)
    return report.exit_code(args.fail_on)


def _is_url(value: str) -> bool:
    return value.lower().startswith(("http://", "https://"))


def _file_url(target: str, filename: str) -> str:
    """``https://site/`` -> ``https://site/<filename>``; a URL that already names a file is kept."""
    parts = urlsplit(target)
    if parts.path in ("", "/"):
        return f"{parts.scheme}://{parts.netloc}/{filename}"
    return target


# -- handlers -----------------------------------------------------------------------------------------------


def _audit(args: argparse.Namespace) -> int:
    with make_client() as client:
        report = audit_site(
            args.url, client=client, max_pages=args.max_pages, delay=args.delay, check_links=args.check_links
        )
    return _report_out(report, args)


def _page(args: argparse.Namespace) -> int:
    with make_client() as client:
        report = audit_page(args.url, client=client)
    return _report_out(report, args)


def _load_robots(target: str) -> RobotsTxt:
    if _is_url(target):
        parts = urlsplit(target)
        url = target if parts.path.endswith("/robots.txt") else f"{parts.scheme}://{parts.netloc}/robots.txt"
        with make_client() as client:
            robots = RobotsTxt.from_fetch(fetch(client, url))
        robots.url = url
        return robots
    return RobotsTxt.parse(Path(target).read_text(encoding="utf-8"), url=target)


def _cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _table(headers: list[str], rows: list[list[Any]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(_cell(v) for v in row) + " |" for row in rows]
    return "\n".join(lines)


def _bots(args: argparse.Namespace) -> int:
    registry = load_registry()
    if args.list:
        if args.format == "json":
            _emit(json.dumps([vars(b) for b in registry.bots], indent=2), args.output)
            return 0
        rows = [[b.token, b.vendor, b.purpose, b.robots, b.engine, b.source] for b in registry.bots]
        text = f"# AI crawler registry (checked {registry.checked})\n\n{registry.note}\n\n"
        text += _table(["Token", "Vendor", "Purpose", "robots.txt", "Engine", "Source"], rows)
        _emit(text, args.output)
        return 0
    if not args.target:
        raise ValueError("give a site URL or a robots.txt file, or use --list")
    robots = _load_robots(args.target)
    matrix = access_matrix(robots, args.path, registry)
    report = Report(target=robots.url or args.target, checks=["robots.txt", "ai-crawlers"])
    report.add(check_bots(robots, url=robots.url or args.target, path=args.path, registry=registry))
    if args.format == "json":
        payload = {
            "robots": robots.url or args.target,
            "path": args.path,
            "registry_checked": registry.checked,
            "matrix": [row.as_dict() for row in matrix],
            "report": report.as_dict(),
        }
        _emit(json.dumps(payload, indent=2, ensure_ascii=False), args.output)
    else:
        rows = [
            [r.bot.token, r.bot.vendor, r.bot.purpose, "yes" if r.allowed else "no", r.decided_by]
            for r in matrix
        ]
        text = f"# AI crawler access: {robots.url or args.target} (path {args.path})\n\n"
        text += f"Registry checked {registry.checked}.\n\n"
        text += _table(["Crawler", "Vendor", "Purpose", "Allowed", "Decided by"], rows) + "\n\n"
        text += report.to_markdown()
        _emit(text, args.output)
    return report.exit_code(args.fail_on)


def _llms_check(args: argparse.Namespace) -> int:
    report = Report(target=args.target, checks=["llms.txt"])
    with make_client() as client:
        if _is_url(args.target):
            url = _file_url(args.target, "llms.txt")
            report.target = url
            findings, unverified, _ = llmstxt.check_fetched(
                fetch(client, url), client=client, check_links_too=args.check_links
            )
        else:
            doc = llmstxt.parse(Path(args.target).read_text(encoding="utf-8"))
            findings, unverified = llmstxt.validate(doc, url=args.target), []
            if args.check_links:
                more, unverified = llmstxt.check_links(doc, client, url=args.target)
                findings += more
    report.add(findings)
    for item in unverified:
        report.could_not_verify(item)
    return _report_out(report, args)


def _llms_generate(args: argparse.Namespace) -> int:
    source = args.from_sitemap
    parts = urlsplit(source)
    site = f"{parts.scheme}://{parts.netloc}/"
    is_sitemap = parts.path.lower().endswith((".xml", ".xml.gz", ".gz"))
    with make_client() as client:
        robots = RobotsTxt.from_fetch(fetch(client, site + "robots.txt"))

        def allowed(url: str) -> bool:
            return robots.allowed(CRAWLER_TOKEN, url)

        scan = scan_sitemaps(
            client,
            site,
            [source] if is_sitemap else (robots.sitemaps or None),
            delay=args.delay,
            allowed=allowed,
        )
        pages: list[tuple[str, str, str]] = []
        skipped: list[str] = list(scan.unverified)
        same_host = [u for u in scan.urls if urlsplit(u).netloc == parts.netloc]
        skipped += [f"{u}: on another host" for u in scan.urls if u not in same_host]
        for index, url in enumerate(same_host[: args.max_pages]):
            if not allowed(url):
                skipped.append(f"{url}: robots.txt disallows the Answerable crawler")
                continue
            if index and args.delay:
                time.sleep(args.delay)
            facts = fetch_page(client, url)
            if facts.error or facts.status >= 400 or not facts.is_html:
                skipped.append(f"{url}: {facts.error or f'HTTP {facts.status}'}")
                continue
            title = (facts.h1s[0] if facts.h1s else "") or facts.title or url
            pages.append((title, url, facts.meta_description or ""))
    for line in skipped:
        print(f"skipped {line}", file=sys.stderr)
    if not pages:
        print("answerable: no pages could be read from the sitemap", file=sys.stderr)
        return 1
    text = llmstxt.generate(args.name, args.summary, pages, pages_section=args.section)
    _emit(text, args.output)
    return 0


def _robots_test(args: argparse.Namespace) -> int:
    robots = _load_robots(args.target)
    decision = robots.decide(args.token, args.path)
    if args.format == "json":
        payload = {
            "token": args.token,
            "path": decision.path,
            "allowed": decision.allowed,
            "decided_by": decision.explain(),
        }
        print(json.dumps(payload, indent=2))
    else:
        verdict = "allowed" if decision.allowed else "blocked"
        print(f"{args.token} {verdict} {decision.path}: {decision.explain()}")
    return 0 if decision.allowed else 1
