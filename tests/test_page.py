from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from answerable.findings import Finding
from answerable.http import Fetched
from answerable.page import RULES, check_page, facts_from_fetch, fetch_page, parse_html, word_count

FIXTURES = Path(__file__).parent / "fixtures" / "site"
ARTICLE_URL = "https://www.example.com/guides/sitemaps"


def rules(findings: list[Finding]) -> list[str]:
    return sorted(f.rule for f in findings)


def html(body: str, head: str = "") -> str:
    canonical = "" if 'rel="canonical"' in head else '<link rel="canonical" href="https://a.example/p">'
    return (
        '<!doctype html><html lang="en"><head><title>A page title that is fine</title>'
        f'<meta name="description" content="A description.">{canonical}'
        '<meta property="og:title" content="T"><meta property="og:image" content="https://a.example/i.png">'
        '<link rel="alternate" type="text/markdown" href="/p.md">'
        f"{head}</head><body>{body}</body></html>"
    )


def check(body: str, head: str = "", **kwargs: object) -> list[str]:
    return rules(check_page(parse_html(html(body, head), "https://a.example/p", **kwargs)))  # type: ignore[arg-type]


def test_article_facts() -> None:
    facts = parse_html((FIXTURES / "article.html").read_text(encoding="utf-8"), ARTICLE_URL)
    assert facts.title == "How to read a sitemap | Sample Store"  # the <svg><title> is not the page title
    assert facts.title_count == 1
    assert facts.lang == "en-GB"
    assert facts.meta_description == "What a sitemap lists, how lastmod works, and when a site needs one."
    assert facts.canonicals == [ARTICLE_URL]
    assert facts.markdown_alternates == ["https://www.example.com/guides/sitemaps.md"]
    assert facts.describedby == ["https://www.example.com/llms.txt"]
    assert facts.h1s == ["How to read a sitemap"]
    assert facts.headings == [
        (1, "How to read a sitemap"),
        (2, "What does lastmod mean?"),
        (3, "Is lastmod required?"),
    ]
    assert facts.json_ld[0]["headline"] == "How to read a sitemap"  # HTML comment wrapper tolerated
    assert facts.json_ld_types == ["BlogPosting"]
    assert facts.is_article
    assert ("itemprop datePublished", "2026-10-01") in facts.dates
    assert ("JSON-LD dateModified", "2026-10-05") in facts.dates
    assert facts.images == 2 and facts.images_without_alt == []
    assert facts.links == ["https://www.example.com/guides/robots", "https://other.example.org/x"]
    assert "not a heading" not in facts.visible_text
    assert "A sitemap is an XML file" in facts.visible_text
    assert facts.og["og:type"] == "article"


def test_article_findings() -> None:
    facts = parse_html((FIXTURES / "article.html").read_text(encoding="utf-8"), ARTICLE_URL)
    findings = check_page(facts)
    assert rules(findings) == ["page.question-answer-length"]
    assert findings[0].evidence == "'Is lastmod required?' -> 1 words"


def test_messy_page() -> None:
    facts = parse_html(
        (FIXTURES / "messy.html").read_text(encoding="utf-8"),
        "https://www.example.com/a",
        headers={"X-Robots-Tag": "googlebot: noarchive"},
    )
    assert facts.visible_text.startswith("Body text started")  # an unclosed <head> ends at body content
    assert facts.blocks[0] == ("p", 0, "Body text started without closing head.")
    assert ("p", 0, "First paragraph") in facts.blocks  # <div> closes the open <p>
    findings = {f.rule: f for f in check_page(facts)}
    assert set(findings) == {
        "page.title-length",
        "page.description-missing",
        "page.canonical-multiple",
        "page.noindex",
        "page.lang-missing",
        "page.h1-count",
        "page.heading-jump",
        "page.jsonld-invalid",
        "page.og-missing",
        "page.img-alt-missing",
        "page.markdown-alternate",
    }
    assert findings["page.noindex"].evidence == '<meta name="googlebot" content="noindex">'
    assert findings["page.heading-jump"].evidence == "h2 'Section one' -> h4 'Deep'"
    assert findings["page.jsonld-invalid"].severity == "error"
    assert findings["page.jsonld-invalid"].evidence.startswith("block 1:")
    assert findings["page.img-alt-missing"].message == "1 of 1 image(s) have no alt attribute."
    assert findings["page.og-missing"].message.startswith("Open Graph og:title and og:image missing")
    assert findings["page.h1-count"].message.startswith("The page has 0 H1")


def test_clean_page_has_no_findings() -> None:
    body = "<h1>What is a canonical link?</h1><p>" + "word " * 50 + "</p>"
    assert check(body) == []


@pytest.mark.parametrize(
    ("body", "head", "expected"),
    [
        (
            "<h1>T</h1><p>x</p>",
            '<link rel="canonical" href="https://a.example/other">',
            ["page.canonical-elsewhere"],
        ),
        (
            "<h1>T</h1><p>x</p>",
            '<link rel="canonical" href="https://a.example/p">',
            [],
        ),  # duplicate of the same URL
        (
            "<h1>T</h1><p>x</p>",
            '<link rel="canonical" href="https://b.example/p">',
            [],
        ),  # off-site is a site check
        ("<h1>T</h1><p>x</p>", '<meta name="robots" content="none">', ["page.noindex"]),
        ("<h1>T</h1><p>x</p>", '<meta name="robots" content="index, follow">', []),
        ("<h1>A</h1><h1>B</h1><p>x</p>", "", ["page.h1-count"]),
        ("<h1>T</h1><h2>Next</h2><p>x</p>", "", ["page.answer-first"]),
        ("<h1>T</h1>", "", ["page.answer-first"]),
        ("<h1>T</h1><h3>Sub</h3><p>x</p>", "", ["page.heading-jump"]),
        ("<h1>T</h1><p>" + "w " * 81 + "</p>", "", ["page.answer-first"]),
        ("<h1>T</h1><p>" + "w " * 80 + "</p>", "", []),
        ("<h1>T</h1><p>x</p><h2>Why?</h2><p>" + "w " * 24 + "</p>", "", ["page.question-answer-length"]),
        ("<h1>T</h1><p>x</p><h2>Why?</h2><p>" + "w " * 25 + "</p>", "", []),
        ("<h1>T</h1><p>x</p><h2>Why?</h2><p>" + "w " * 81 + "</p>", "", ["page.question-answer-length"]),
        ("<h1>T</h1><p>x</p><h2>Why?</h2>", "", ["page.question-answer-length"]),
        ("<h1>T</h1><p>x</p><h4>Why?</h4><p>short</p>", "", ["page.heading-jump"]),  # only H2/H3 questions
        ("<article><h1>T</h1><p>x</p></article>", "", ["page.dates-missing"]),
        ("<article><h1>T</h1><p>x <time datetime='2026-01-02'>2 Jan</time></p></article>", "", []),
        ('<h1>T</h1><p>x</p><img src="a.png"><img src="b.png" alt="">', "", ["page.img-alt-missing"]),
    ],
)
def test_page_rules(body: str, head: str, expected: list[str]) -> None:
    assert check(body, head) == expected


def test_title_rules() -> None:
    no_title = parse_html("<html lang='en'><body><h1>T</h1><p>x</p></body></html>", "https://a.example/")
    assert "page.title-missing" in rules(check_page(no_title))
    long_title = parse_html(f"<title>{'x' * 71}</title>", "https://a.example/")
    assert "page.title-length" in rules(check_page(long_title))
    unclosed = parse_html("<title>Unclosed title text", "https://a.example/")
    assert unclosed.title == "Unclosed title text"


def test_header_noindex_and_lang() -> None:
    facts = parse_html(html("<h1>T</h1><p>x</p>"), "https://a.example/p", headers={"X-Robots-Tag": "noindex"})
    finding = next(f for f in check_page(facts) if f.rule == "page.noindex")
    assert finding.evidence == "X-Robots-Tag: noindex"
    facts = parse_html(
        html("<h1>T</h1><p>x</p>"), "https://a.example/p", headers={"x-robots-tag": "otherbot: none"}
    )
    assert "page.noindex" in rules(check_page(facts))


def test_status_and_content_type() -> None:
    gone = Fetched(
        url="https://a.example/x", status=404, headers={"content-type": "text/html"}, text="<h1>Gone</h1>"
    )
    findings = check_page(facts_from_fetch(gone))
    assert rules(findings) == ["page.status"] and findings[0].severity == "error"
    pdf = Fetched(
        url="https://a.example/f.pdf", status=200, headers={"content-type": "application/pdf"}, text="%PDF"
    )
    facts = facts_from_fetch(pdf)
    assert not facts.is_html and rules(check_page(facts)) == ["page.not-html"]
    no_type = Fetched(
        url="https://a.example/", status=200, headers={}, text="<!doctype html><title>T</title>"
    )
    assert facts_from_fetch(no_type).title == "T"
    failed = Fetched(url="https://a.example/", status=0, headers={}, text="", error="ConnectError: x")
    assert facts_from_fetch(failed).error == "ConnectError: x"


def test_base_href_and_redirects() -> None:
    facts = parse_html(
        '<base href="https://cdn.example/root/"><a href="page">p</a><link rel="canonical" href="c">',
        "https://a.example/",
        final_url="https://a.example/final",
    )
    assert facts.links == ["https://cdn.example/root/page"]
    assert facts.canonicals == ["https://cdn.example/root/c"]
    assert facts.final_url == "https://a.example/final"


def test_fetch_page() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, html=html("<h1>Fetched</h1><p>x</p>"))

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        facts = fetch_page(client, "https://a.example/p")
    assert facts.h1s == ["Fetched"] and facts.status == 200


def test_word_count() -> None:
    assert word_count("It's a well-known fact, isn’t it?") == 6
    assert word_count("") == 0


def test_rules_table() -> None:
    for severity, source, checked in RULES.values():
        assert (
            severity in ("error", "warning", "info")
            and source.startswith("https://")
            and checked == "2026-12-04"
        )


def test_listing_page_with_article_cards_is_not_an_article() -> None:
    from answerable.page import check_page, parse_html

    cards = "".join(f"<article><h3>Card {i}</h3><p>Short text.</p></article>" for i in range(3))
    listing = parse_html(
        f'<html lang="en"><head><title>Products</title></head><body><h1>Products</h1>{cards}</body></html>',
        "https://www.example.com/products/",
    )
    assert listing.article_elements == 3 and not listing.is_article
    assert "page.dates-missing" not in [f.rule for f in check_page(listing)]

    single = parse_html(
        '<html lang="en"><head><title>Guide</title></head><body><nav>x</nav>'
        "<article><h1>Guide</h1><p>Answer.</p></article></body></html>",
        "https://www.example.com/guide/",
    )
    assert single.is_article
    assert "page.dates-missing" in [f.rule for f in check_page(single)]
