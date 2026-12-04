from __future__ import annotations

import httpx
import pytest

from answerable import llmstxt
from answerable.findings import Finding
from answerable.http import Fetched

GOOD = """\
# Example Co

> Short, sourced guides for small websites.

Base URL: https://www.example.com/

Guides are written in plain English.

### Conventions

Every guide is dated.

```
# not a heading: inside a code block
```

## Guides

Our main guides.

- [What is llms.txt?](https://www.example.com/guides/llms.md): what the file is
- [Robots groups](guides/robots.md)
- [Glossary](/glossary.md):terms
  used across the guides

## Optional

- [Old page](https://www.example.com/old.html)
"""


def rules(findings: list[Finding]) -> list[str]:
    return [f.rule for f in findings]


def test_parse_structure() -> None:
    doc = llmstxt.parse("﻿" + GOOD)
    assert doc.title == "Example Co"
    assert doc.summary == "Short, sourced guides for small websites."
    assert doc.base_url == "https://www.example.com/"
    assert "Every guide is dated." in doc.details
    assert "# not a heading" in doc.details
    assert [s.name for s in doc.sections] == ["Guides", "Optional"]
    guides = doc.section("Guides")
    assert guides is not None and guides.summary == "Our main guides."
    assert [(link.name, link.url, link.notes) for link in guides.links] == [
        ("What is llms.txt?", "https://www.example.com/guides/llms.md", "what the file is"),
        ("Robots groups", "guides/robots.md", ""),
        ("Glossary", "/glossary.md", "terms used across the guides"),
    ]
    assert doc.section("Missing") is None
    assert doc.issues == []


def test_valid_file_has_only_the_optional_note() -> None:
    findings = llmstxt.validate(GOOD, url="https://www.example.com/llms.txt")
    assert rules(findings) == ["llmstxt.optional-section"]
    assert findings[0].severity == "info"
    assert findings[0].url == "https://www.example.com/llms.txt:26"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", ["llmstxt.no-h1", "llmstxt.no-summary"]),
        ("## Only a section\n\n- [a](https://a.example/)\n", ["llmstxt.no-h1", "llmstxt.no-summary"]),
        ("# Name\n\nNo quote here.\n", ["llmstxt.no-summary"]),
        ("# Name\n> Summary\n\n# Second\n", ["llmstxt.multiple-h1"]),
        ("# Name\n> S\n\n## Docs\n\n- [a](https://a.example/)\n\n# Again\n", ["llmstxt.multiple-h1"]),
        ("# Name\n> S\n\n## Docs\n\n- a page: https://a.example/\n", ["llmstxt.bad-link-line"]),
        ("# Name\n> S\n\n## Docs\n\n- [a](https://a.example/)\ntrailing prose\n", ["llmstxt.bad-link-line"]),
        ("# Name\n> S\n\n## About us\n\nWe write guides.\n", ["llmstxt.h2-in-details"]),
        ("# Name\n> S\n\n## Docs\n\nOne.\n\nTwo.\n\n- [a](https://a.example/)\n", ["llmstxt.h2-in-details"]),
        ("# Name\n> S\n\n## Docs\n\n- [a](/a.md)\n", ["llmstxt.relative-without-base"]),
        ("# Name\n> S\n\nBase URL: https://a.example/\n\n## Docs\n\n- [a](/a.md)\n", []),
    ],
)
def test_validation_rules(text: str, expected: list[str]) -> None:
    assert rules(llmstxt.validate(text)) == expected


def test_severities_and_line_numbers() -> None:
    findings = llmstxt.validate("Intro text\n", url="https://a.example/llms.txt")
    no_h1 = findings[0]
    assert no_h1.rule == "llmstxt.no-h1" and no_h1.severity == "error"
    assert no_h1.url == "https://a.example/llms.txt:1" and no_h1.evidence == "Intro text"
    assert llmstxt.RULES["llmstxt.no-summary"][0] == "warning"
    assert all(f.source == "https://llmstxt.org/" and f.checked == "2026-12-04" for f in findings)


def test_base_url_must_stand_alone() -> None:
    doc = llmstxt.parse("# N\n> S\n\nSome text\nBase URL: https://a.example/\n")
    assert doc.base_url == ""
    assert "Base URL" in doc.details


def test_generate_round_trip() -> None:
    pages = [
        ("Home", "https://www.example.com/", "Start here."),
        ("What is [llms.txt]?", "https://www.example.com/guides/llms txt.html", "  A plain\n guide. "),
    ]
    sections = {"Policies": [("Privacy", "https://www.example.com/privacy", "")]}
    text = llmstxt.generate(
        "Example Co",
        "Short, sourced guides.",
        pages,
        sections,
        details="Written in plain English.",
        base_url="https://www.example.com/",
    )
    assert llmstxt.validate(text) == []
    doc = llmstxt.parse(text)
    assert doc.title == "Example Co"
    assert doc.summary == "Short, sourced guides."
    assert doc.base_url == "https://www.example.com/"
    assert doc.details == "Written in plain English."
    assert [s.name for s in doc.sections] == ["Pages", "Policies"]
    assert [(link.name, link.url, link.notes) for link in doc.links()] == [
        ("Home", "https://www.example.com/", "Start here."),
        ("What is (llms.txt)?", "https://www.example.com/guides/llms%20txt.html", "A plain guide."),
        ("Privacy", "https://www.example.com/privacy", ""),
    ]


def test_generate_minimal_and_errors() -> None:
    text = llmstxt.generate("Name", "", [])
    assert text == "# Name\n"
    assert llmstxt.parse(text).title == "Name"
    with pytest.raises(ValueError):
        llmstxt.generate("  ", "S", [])


def _client(routes: dict[str, int]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(routes.get(str(request.url), 404), text="ok")

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_check_links() -> None:
    doc = llmstxt.parse(
        "# N\n> S\n\n## Docs\n\n- [ok](https://a.example/ok)\n- [gone](https://a.example/gone)\n"
        "- [rel](/ok)\n- [dup](https://a.example/ok)\n"
    )
    with _client({"https://a.example/ok": 200, "https://a.example/gone": 404}) as client:
        findings, unverified = llmstxt.check_links(doc, client, url="https://a.example/llms.txt")
    assert rules(findings) == ["llmstxt.broken-link"]
    assert findings[0].evidence == "https://a.example/gone -> HTTP 404"
    assert findings[0].url == "https://a.example/llms.txt:7"
    assert unverified == []

    with _client({}) as client:
        _, unverified = llmstxt.check_links(doc, client, url="local/llms.txt", limit=1)
    assert any("relative" in u for u in unverified)
    assert any("not checked (limit 1)" in u for u in unverified)


def test_check_links_network_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    doc = llmstxt.parse("# N\n> S\n\n## Docs\n\n- [a](https://a.example/a)\n- [b](https://a.example/b)\n")
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        findings, unverified = llmstxt.check_links(doc, client, delay=0.001)
    assert findings == []
    assert len(unverified) == 2 and "ConnectError" in unverified[0]


def _fetched(status: int, text: str = "", content_type: str = "text/plain") -> Fetched:
    return Fetched(
        url="https://a.example/llms.txt", status=status, headers={"content-type": content_type}, text=text
    )


def test_check_fetched() -> None:
    findings, unverified, doc = llmstxt.check_fetched(_fetched(404))
    assert rules(findings) == ["llmstxt.missing"] and doc is None and unverified == []
    assert findings[0].severity == "info" and "not needed for Google Search" in findings[0].message

    findings, _, _ = llmstxt.check_fetched(_fetched(200, "<!doctype html><html></html>", "text/html"))
    assert rules(findings) == ["llmstxt.missing"] and "HTML" in findings[0].evidence

    findings, unverified, doc = llmstxt.check_fetched(_fetched(503))
    assert findings == [] and doc is None and "HTTP 503" in unverified[0]

    findings, _, doc = llmstxt.check_fetched(
        _fetched(200, "# Name\n\n## Docs\n\n- [a](https://a.example/a)\n")
    )
    assert doc is not None and rules(findings) == ["llmstxt.no-summary"]

    with _client({}) as client:
        findings, _, _ = llmstxt.check_fetched(
            _fetched(200, "# N\n> S\n\n## Docs\n\n- [a](https://a.example/a)\n"),
            client=client,
            check_links_too=True,
        )
    assert rules(findings) == ["llmstxt.broken-link"]


def test_html_comments_are_not_list_lines() -> None:
    # Seen on a real site: generated-block markers inside a section.
    text = (
        "# Example Co\n\n> Guides.\n\n## Products\n\n<!-- products:start -->\n"
        "- [One](https://www.example.com/one/): first\n<!--\n  a multi-line\n  comment\n-->\n"
        "- [Two](https://www.example.com/two/)\n<!-- products:end -->\n"
    )
    doc = llmstxt.parse(text)
    assert [link.name for link in doc.sections[0].links] == ["One", "Two"]
    assert "llmstxt.bad-link-line" not in rules(llmstxt.validate(doc))
