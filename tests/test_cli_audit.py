"""End-to-end: serve ``examples/site`` from an in-process ``http.server`` and run the CLI against it.

Every client the CLI makes is guarded: requests to anything but 127.0.0.1 are refused and recorded, so the
suite can assert that no real network was touched.
"""

from __future__ import annotations

import importlib.util
import json
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

import answerable.cli_audit as cli_audit
from answerable.bots import load_registry
from answerable.cli import main
from answerable.http import ACCEPT, USER_AGENT

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "examples" / "site"
ROBOTS_FILE = str(SITE / "robots.txt")
LLMS_FILE = str(SITE / "llms.txt")
OUTSIDE: list[str] = []


def _load_server_module() -> Any:
    spec = importlib.util.spec_from_file_location("serve_site", ROOT / "examples" / "serve_site.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _refuse(request: httpx.Request) -> httpx.Response:
    OUTSIDE.append(str(request.url))
    raise httpx.ConnectError("network is disabled in tests", request=request)


def guarded_client() -> httpx.Client:
    return httpx.Client(
        timeout=10,
        follow_redirects=True,
        max_redirects=5,
        headers={"User-Agent": USER_AGENT, "Accept": ACCEPT},
        mounts={"all://127.0.0.1": httpx.HTTPTransport(), "all://": httpx.MockTransport(_refuse)},
    )


@pytest.fixture(scope="module")
def origin() -> Iterator[str]:
    server = _load_server_module().make_server()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


@pytest.fixture(autouse=True)
def no_outside_network(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    OUTSIDE.clear()
    monkeypatch.setattr(cli_audit, "make_client", guarded_client)
    yield
    assert OUTSIDE == [], f"tests must not reach the network: {OUTSIDE}"


def run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    code = main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def by_url(findings: list[dict[str, str]], url: str) -> list[str]:
    return sorted(f["rule"] for f in findings if f["url"] == url)


def test_audit_example_site_json(origin: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out_file = tmp_path / "report.json"
    code, out, err = run(
        capsys,
        "audit",
        origin,
        "--delay",
        "0",
        "--format",
        "json",
        "--output",
        str(out_file),
        "--fail-on",
        "never",
    )
    assert code == 0 and out == "" and "wrote" in err
    report = json.loads(out_file.read_text(encoding="utf-8"))
    assert set(report) == {"target", "started", "checks", "counts", "findings", "unverified"}
    assert "score" not in out_file.read_text(encoding="utf-8").lower()
    findings = report["findings"]
    assert all(f["source"].startswith("https://") and f["checked"] == "2026-12-04" for f in findings)

    # the two clean pages
    assert by_url(findings, f"{origin}/guides/what-is-llms-txt.html") == []
    assert by_url(findings, f"{origin}/") == ["page.markdown-alternate", "site.duplicate-title"]
    assert by_url(findings, f"{origin}/guides/robots-txt-groups.html") == [
        "page.markdown-alternate",
        "page.question-answer-length",
        "schema.faq-no-rich-result",
    ]
    # the page with problems
    assert by_url(findings, f"{origin}/old-page.html") == [
        "page.description-missing",
        "page.h1-count",
        "page.heading-jump",
        "page.img-alt-missing",
        "page.jsonld-invalid",
        "page.lang-missing",
        "page.markdown-alternate",
        "page.noindex",
        "page.og-missing",
        "schema.faq-no-rich-result",
        "schema.faq-not-visible",
        "schema.offer-price",
        "schema.rating-not-visible",
        "site.canonical-offsite",
    ]
    assert by_url(findings, f"{origin}/missing.html") == ["page.status"]
    # robots.txt and the AI crawlers
    robots = [f for f in findings if f["url"] == f"{origin}/robots.txt"]
    unverified_note = next(b.unverified for b in load_registry().bots if b.unverified).split(":")[0]
    assert sorted((f["rule"], f["evidence"].split(":")[0]) for f in robots) == [
        ("robots.ai-search-blocked", "PerplexityBot"),
        ("robots.bot-unverified", unverified_note),
        ("robots.training-blocked", "CCBot"),
        ("robots.training-blocked", "GPTBot"),
        ("robots.training-blocked", "Google-Extended"),
    ]
    # sitemap and llms.txt
    assert by_url(findings, f"{origin}/sitemap.xml") == ["sitemap.lastmod-future", "sitemap.off-host"]
    assert by_url(findings, f"{origin}/llms.txt:13") == ["llmstxt.optional-section"]
    assert report["counts"] == {"error": 2, "warning": 11, "info": 15}
    assert report["unverified"] == [
        f"{origin}/drafts/upcoming.html: robots.txt disallows the Answerable crawler "
        '(line 4 "Disallow: /drafts/" '
        "(User-agent: *))"
    ]


def test_audit_markdown_and_exit_code(origin: str, capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, "audit", origin + "/", "--delay", "0", "--check-links")
    assert code == 1  # errors exist and --fail-on defaults to error
    assert out.startswith(f"# Answerable report: {origin}/\n")
    assert "Errors 2, warnings 12, info 15." in out
    assert "## Errors" in out and "## Warnings" in out and "## Could not verify" in out
    assert f"- **page.status** ({origin}/missing.html): The page answers HTTP 404." in out
    assert (
        f"- **llmstxt.broken-link** ({origin}/llms.txt:11): The llms.txt link 'Glossary' answers HTTP 404."
        in out
    )
    assert "  - Source: https://www.w3.org/TR/json-ld11/, checked 2026-12-04" in out
    code, _, _ = run(capsys, "audit", origin, "--delay", "0", "--max-pages", "1", "--fail-on", "never")
    assert code == 0


def test_page_command(origin: str, capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, "page", f"{origin}/guides/what-is-llms-txt.html", "--fail-on", "info")
    assert code == 0
    assert "Errors 0, warnings 0, info 0." in out
    code, out, _ = run(capsys, "page", f"{origin}/old-page.html", "--format", "json", "--fail-on", "warning")
    assert code == 1
    assert json.loads(out)["counts"]["error"] == 1


def test_bots_command(origin: str, capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, "bots", origin)
    assert code == 0
    assert out.startswith(f"# AI crawler access: {origin}/robots.txt (path /)")
    assert "| Crawler | Vendor | Purpose | Allowed | Decided by |" in out
    assert (
        '| PerplexityBot | Perplexity | search | no | line 17 "Disallow: /" (User-agent: PerplexityBot) |'
        in out
    )
    assert "| OAI-SearchBot | OpenAI | search | yes | no rule in User-agent: * matches |" in out
    assert "robots.ai-search-blocked" in out

    code, out, _ = run(
        capsys, "bots", ROBOTS_FILE, "--path", "/guides/robots-txt-groups.html", "--format", "json"
    )
    data = json.loads(out)
    rows = {row["token"]: row for row in data["matrix"]}
    assert rows["ClaudeBot"]["allowed"] is False
    assert rows["ClaudeBot"]["decided_by"] == 'line 21 "Disallow: /guides/" (User-agent: ClaudeBot)'
    assert data["registry_checked"] == "2026-12-04" and data["path"] == "/guides/robots-txt-groups.html"
    assert code == 0


def test_bots_list(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, "bots", "--list")
    assert code == 0
    assert out.startswith("# AI crawler registry (checked 2026-12-04)")
    assert (
        "| GPTBot | OpenAI | training | unstated | ChatGPT | https://developers.openai.com/api/docs/bots |"
        in out
    )
    code, out, _ = run(capsys, "bots", "--list", "--format", "json")
    assert json.loads(out)[0]["token"] == "GPTBot"
    code, _, err = run(capsys, "bots")
    assert code == 2 and "--list" in err
    code, _, err = run(capsys, "bots", str(tmp_path / "missing-robots.txt"))
    assert code == 2


def test_robots_test_command(origin: str, capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, "robots", "test", ROBOTS_FILE, "ClaudeBot", "/guides/robots-txt-groups.html")
    assert code == 1
    assert (
        out == "ClaudeBot blocked /guides/robots-txt-groups.html: "
        'line 21 "Disallow: /guides/" (User-agent: ClaudeBot)\n'
    )
    code, out, _ = run(capsys, "robots", "test", ROBOTS_FILE, "claudebot", "/guides/what-is-llms-txt.html")
    assert code == 0 and "allowed" in out and "line 22" in out
    code, out, _ = run(
        capsys,
        "robots",
        "test",
        f"{origin}/robots.txt",
        "Answerable",
        f"{origin}/drafts/x",
        "--format",
        "json",
    )
    assert code == 1
    assert json.loads(out) == {
        "token": "Answerable",
        "path": "/drafts/x",
        "allowed": False,
        "decided_by": 'line 4 "Disallow: /drafts/" (User-agent: *)',
    }
    code, _, _ = run(capsys, "robots", "test", f"{origin}/any/page", "Answerable", "/drafts/published-notes")
    assert code == 0  # the site URL resolves to /robots.txt; the longer Allow wins


def test_llms_check_command(
    origin: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, _ = run(capsys, "llms", "check", origin)
    assert code == 0
    assert "llmstxt.optional-section" in out and f"Answerable report: {origin}/llms.txt" in out
    code, out, _ = run(capsys, "llms", "check", f"{origin}/llms.txt", "--check-links", "--format", "json")
    assert [f["rule"] for f in json.loads(out)["findings"]] == [
        "llmstxt.broken-link",
        "llmstxt.optional-section",
    ]
    code, out, _ = run(capsys, "llms", "check", LLMS_FILE, "--format", "json", "--fail-on", "info")
    assert code == 1 and json.loads(out)["target"] == LLMS_FILE

    # a local file with --check-links: links point at www.example.com, so use a mock client
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404 if request.url.path == "/glossary.html" else 200)

    monkeypatch.setattr(
        cli_audit, "make_client", lambda: httpx.Client(transport=httpx.MockTransport(handler))
    )
    code, out, _ = run(capsys, "llms", "check", LLMS_FILE, "--check-links")
    assert (
        code == 0
        and "llmstxt.broken-link" in out
        and "https://www.example.com/glossary.html -> HTTP 404" in out
    )


def test_llms_generate_command(origin: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = tmp_path / "llms.txt"
    code, _, err = run(
        capsys,
        "llms",
        "generate",
        "--from-sitemap",
        f"{origin}/sitemap.xml",
        "--name",
        "Example Co",
        "--summary",
        "Short, sourced guides for small websites.",
        "--delay",
        "0",
        "--output",
        str(target),
    )
    assert code == 0
    text = target.read_text(encoding="utf-8")
    assert text.startswith("# Example Co\n\n> Short, sourced guides for small websites.\n\n## Pages\n")
    assert f"- [What is llms.txt?]({origin}/guides/what-is-llms-txt.html): What llms.txt is" in text
    assert text.count("\n- [") == 4  # home, two guides, old page
    assert "skipped" in err and "drafts/upcoming.html" in err and "missing.html: HTTP 404" in err
    assert "partner.example.net/joint-guide.html: on another host" in err

    code, out, _ = run(
        capsys,
        "llms",
        "generate",
        "--from-sitemap",
        origin,
        "--name",
        "Example Co",
        "--summary",
        "S.",
        "--delay",
        "0",
        "--max-pages",
        "1",
        "--section",
        "Start here",
    )
    assert code == 0 and "## Start here" in out and out.count("\n- [") == 1
    run(capsys, "llms", "check", str(target), "--fail-on", "info")


def test_llms_generate_without_pages(origin: str, capsys: pytest.CaptureFixture[str]) -> None:
    code, out, err = run(
        capsys,
        "llms",
        "generate",
        "--from-sitemap",
        f"{origin}/no-sitemap.xml",
        "--name",
        "N",
        "--summary",
        "S",
    )
    assert code == 1 and out == "" and "no pages could be read" in err
