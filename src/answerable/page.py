"""One HTML page: what it says about itself (title, description, canonical, headings, JSON-LD, dates...) and
the checks that read those facts.

Parsing uses the standard library's ``html.parser``. ``PageFacts`` is the shared shape other checks read
(``schema.py`` uses ``json_ld`` and ``visible_text``; ``crawl.py`` compares titles across pages).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx

from ._rules import CHECKED, METHOD_URL, RuleTable, make_finding
from .findings import Finding
from .http import Fetched, fetch
from .schema import ARTICLE, iter_nodes, node_types

G = "https://developers.google.com/search/docs"
RULES: RuleTable = {
    "page.status": ("error", "https://www.rfc-editor.org/rfc/rfc9110.html#name-status-codes", CHECKED),
    "page.not-html": ("info", METHOD_URL, CHECKED),
    "page.title-missing": ("error", f"{G}/appearance/title-link", CHECKED),
    "page.title-length": ("info", METHOD_URL, CHECKED),
    "page.description-missing": ("warning", f"{G}/appearance/snippet", CHECKED),
    "page.canonical-missing": ("info", f"{G}/crawling-indexing/consolidate-duplicate-urls", CHECKED),
    "page.canonical-multiple": ("warning", f"{G}/crawling-indexing/consolidate-duplicate-urls", CHECKED),
    "page.canonical-elsewhere": ("info", f"{G}/crawling-indexing/consolidate-duplicate-urls", CHECKED),
    "page.noindex": ("warning", f"{G}/crawling-indexing/block-indexing", CHECKED),
    "page.lang-missing": (
        "info",
        "https://www.w3.org/WAI/WCAG22/Understanding/language-of-page.html",
        CHECKED,
    ),
    "page.h1-count": ("warning", METHOD_URL, CHECKED),
    "page.heading-jump": ("info", METHOD_URL, CHECKED),
    "page.jsonld-invalid": ("error", "https://www.w3.org/TR/json-ld11/", CHECKED),
    "page.og-missing": ("info", "https://ogp.me/", CHECKED),
    "page.img-alt-missing": (
        "info",
        "https://www.w3.org/WAI/WCAG22/Understanding/non-text-content.html",
        CHECKED,
    ),
    "page.dates-missing": ("info", f"{G}/appearance/publication-dates", CHECKED),
    "page.answer-first": ("info", METHOD_URL, CHECKED),
    "page.question-answer-length": ("info", METHOD_URL, CHECKED),
    "page.markdown-alternate": ("info", "https://llmstxt.org/", CHECKED),
}

TITLE_RANGE = (10, 70)
ANSWER_FIRST_MAX_WORDS = 80
QUESTION_ANSWER_RANGE = (25, 80)  # practice: aim for 40-60 words

_BLOCKS = frozenset(
    [
        "address",
        "article",
        "aside",
        "blockquote",
        "body",
        "details",
        "dialog",
        "div",
        "dl",
        "fieldset",
        "figcaption",
        "figure",
        "footer",
        "form",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hgroup",
        "hr",
        "main",
        "menu",
        "nav",
        "ol",
        "p",
        "pre",
        "search",
        "section",
        "table",
        "ul",
        "li",
    ]
)
_HIDDEN = frozenset({"script", "style", "noscript", "template"})
_HEAD_ONLY = frozenset(
    {"title", "meta", "link", "style", "script", "noscript", "base", "template", "head", "html"}
)
_PAIRED = frozenset({"svg", "title", "script", "p", "h1", "h2", "h3", "h4", "h5", "h6"}) | _HIDDEN
_WORD = re.compile(r"\w+(?:['’-]\w+)*")


def word_count(text: str) -> int:
    return len(_WORD.findall(text))


def _squash(text: str) -> str:
    return " ".join(text.split())


@dataclass
class PageFacts:
    """Everything the checks read from one page. Lists keep document order."""

    url: str
    status: int = 200
    content_type: str = "text/html"
    final_url: str = ""
    error: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    title: str | None = None
    title_count: int = 0
    meta_description: str | None = None
    meta_robots: list[tuple[str, str]] = field(default_factory=list)  # (meta name, content)
    canonicals: list[str] = field(default_factory=list)
    lang: str | None = None
    headings: list[tuple[int, str]] = field(default_factory=list)
    blocks: list[tuple[str, int, str]] = field(default_factory=list)  # ("h", level, text) or ("p", 0, text)
    json_ld: list[Any] = field(default_factory=list)
    json_ld_errors: list[str] = field(default_factory=list)
    og: dict[str, str] = field(default_factory=dict)
    images: int = 0
    images_without_alt: list[str] = field(default_factory=list)
    dates: list[tuple[str, str]] = field(default_factory=list)  # (where, value)
    links: list[str] = field(default_factory=list)
    markdown_alternates: list[str] = field(default_factory=list)
    describedby: list[str] = field(default_factory=list)
    has_article_element: bool = False  # exactly one <article>, and the H1 is inside it
    article_elements: int = 0
    visible_text: str = ""

    @property
    def h1s(self) -> list[str]:
        return [text for level, text in self.headings if level == 1]

    @property
    def is_html(self) -> bool:
        return "html" in self.content_type.lower()

    @property
    def json_ld_types(self) -> list[str]:
        return [t for node in iter_nodes(self.json_ld) for t in node_types(node)]

    @property
    def is_article(self) -> bool:
        return (
            self.has_article_element
            or self.og.get("og:type", "").lower() == "article"
            or bool(ARTICLE.intersection(self.json_ld_types))
        )


class _Parser(HTMLParser):
    def __init__(self, base_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base = base_url
        self.facts = PageFacts(url=base_url)
        self.hidden = 0
        self.in_head = False
        self.svg = 0
        self.in_title = False
        self.title_parts: list[str] = []
        self.heading: tuple[int, list[str]] | None = None
        self.paragraph: list[str] | None = None
        self.jsonld: list[str] | None = None
        self.jsonld_count = 0
        self.text: list[str] = []
        self.itemprop: tuple[str, list[str]] | None = None
        self.article_depth = 0
        self.h1_in_article = False

    # -- helpers ------------------------------------------------------------------------------------------

    def _abs(self, href: str) -> str:
        return urljoin(self.base, href.strip())

    def _close_paragraph(self) -> None:
        if self.paragraph is not None:
            text = _squash("".join(self.paragraph))
            if text:
                self.facts.blocks.append(("p", 0, text))
            self.paragraph = None

    # -- events -------------------------------------------------------------------------------------------

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "head":
            self.in_head = True
        elif tag not in _HEAD_ONLY:
            self.in_head = False  # body content implicitly closes <head>
        if tag in _BLOCKS and self.paragraph is not None:
            self._close_paragraph()
        if tag == "html" and a.get("lang", "").strip():
            self.facts.lang = a["lang"].strip()
        elif tag == "base" and a.get("href"):
            self.base = self._abs(a["href"])
        elif tag == "svg":
            self.svg += 1
        elif tag == "title" and not self.svg:
            self.in_title = True
            self.facts.title_count += 1
            self.title_parts = []
        elif tag == "meta":
            self._meta(a)
        elif tag == "link":
            self._link(a)
        elif tag == "script" and a.get("type", "").split(";")[0].strip().lower() == "application/ld+json":
            self.jsonld = []
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.heading = (int(tag[1]), [])
            if tag == "h1" and self.article_depth:
                self.h1_in_article = True
        elif tag == "p":
            self.paragraph = []
        elif tag == "a" and a.get("href"):
            href = a["href"].strip()
            if not href.lower().startswith(("javascript:", "mailto:", "tel:", "#")):
                self.facts.links.append(self._abs(href).split("#", 1)[0])
        elif tag == "img":
            self.facts.images += 1
            if "alt" not in a:
                self.facts.images_without_alt.append(a.get("src", ""))
        elif tag == "time" and a.get("datetime"):
            self.facts.dates.append(("time", a["datetime"].strip()))
        elif tag == "article":
            self.article_depth += 1
            self.facts.article_elements += 1
        prop = a.get("itemprop", "")
        if prop in ("datePublished", "dateModified"):
            value = a.get("content") or a.get("datetime")
            if value:
                self.facts.dates.append((f"itemprop {prop}", value.strip()))
        if tag in _HIDDEN:
            self.hidden += 1

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag in _PAIRED:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag == "head":
            self.in_head = False
        if tag == "article":
            self.article_depth = max(0, self.article_depth - 1)
        if tag in _HIDDEN:
            self.hidden = max(0, self.hidden - 1)
        if tag == "svg":
            self.svg = max(0, self.svg - 1)
        elif tag == "title" and self.in_title:
            self.in_title = False
            if self.facts.title is None:
                self.facts.title = _squash("".join(self.title_parts))
        elif tag == "script" and self.jsonld is not None:
            self._jsonld("".join(self.jsonld))
            self.jsonld = None
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6") and self.heading is not None:
            level, parts = self.heading
            text = _squash("".join(parts))
            self.facts.headings.append((level, text))
            self.facts.blocks.append(("h", level, text))
            self.heading = None
        elif tag == "p" or (tag in _BLOCKS and self.paragraph is not None):
            self._close_paragraph()

    def handle_data(self, data: str) -> None:
        if self.jsonld is not None:
            self.jsonld.append(data)
            return
        if self.in_title:
            self.title_parts.append(data)
            return
        if self.hidden or self.in_head:
            return
        self.text.append(data)
        if self.heading is not None:
            self.heading[1].append(data)
        if self.paragraph is not None:
            self.paragraph.append(data)

    # -- element handlers ---------------------------------------------------------------------------------

    def _meta(self, a: dict[str, str]) -> None:
        name = a.get("name", "").strip().lower()
        prop = a.get("property", "").strip().lower()
        content = a.get("content", "")
        if name == "description" and self.facts.meta_description is None:
            self.facts.meta_description = _squash(content)
        elif name == "robots" or name.endswith("bot"):
            self.facts.meta_robots.append((name, content.strip()))
        if prop.startswith("og:") and prop not in self.facts.og:
            self.facts.og[prop] = content.strip()

    def _link(self, a: dict[str, str]) -> None:
        rels = a.get("rel", "").lower().split()
        href = a.get("href", "")
        if not href:
            return
        if "canonical" in rels:
            self.facts.canonicals.append(self._abs(href))
        if "alternate" in rels and a.get("type", "").split(";")[0].strip().lower() == "text/markdown":
            self.facts.markdown_alternates.append(self._abs(href))
        if "describedby" in rels:
            self.facts.describedby.append(self._abs(href))

    def _jsonld(self, raw: str) -> None:
        self.jsonld_count += 1
        text = raw.strip()
        if text.startswith("<!--"):
            text = text[4:]
        if text.endswith("-->"):
            text = text[:-3]
        try:
            self.facts.json_ld.append(json.loads(text))
        except ValueError as exc:
            self.facts.json_ld_errors.append(
                f"block {self.jsonld_count}: {exc}; starts {_squash(text)[:80]!r}"
            )


def parse_html(
    html: str,
    url: str,
    *,
    status: int = 200,
    headers: dict[str, str] | None = None,
    final_url: str = "",
) -> PageFacts:
    """Read the facts of one HTML page. ``url`` resolves relative links."""
    headers = {k.lower(): v for k, v in (headers or {}).items()}
    parser = _Parser(final_url or url)
    parser.feed(html)
    parser.close()
    parser._close_paragraph()
    facts = parser.facts
    facts.url = url
    facts.status = status
    facts.final_url = final_url or url
    facts.headers = headers
    facts.content_type = headers.get("content-type", "text/html")
    facts.visible_text = _squash(" ".join(parser.text))
    # One <article> holding the H1 is an article page; several <article> cards make a listing page.
    facts.has_article_element = facts.article_elements == 1 and parser.h1_in_article
    if parser.in_title and facts.title is None:  # an unclosed <title>
        facts.title = _squash("".join(parser.title_parts))
    for node in iter_nodes(facts.json_ld):
        for key in ("datePublished", "dateModified"):
            value = node.get(key)
            if isinstance(value, str) and value.strip():
                facts.dates.append((f"JSON-LD {key}", value.strip()))
    return facts


def facts_from_fetch(fetched: Fetched, url: str = "") -> PageFacts:
    """Build ``PageFacts`` from a fetch result (failed fetches keep ``error`` and no content)."""
    url = url or fetched.url
    if fetched.error or fetched.status == 0:
        return PageFacts(url=url, status=0, error=fetched.error or "no response", content_type="")
    content_type = fetched.headers.get("content-type", "")
    if "html" not in content_type.lower() and not fetched.text.lstrip()[:15].lower().startswith(
        ("<!doctype", "<html")
    ):
        return PageFacts(
            url=url,
            status=fetched.status,
            final_url=fetched.url,
            content_type=content_type,
            headers=fetched.headers,
        )
    return parse_html(
        fetched.text, url, status=fetched.status, headers=fetched.headers, final_url=fetched.url
    )


def fetch_page(client: httpx.Client, url: str) -> PageFacts:
    return facts_from_fetch(fetch(client, url), url)


# -- checks -------------------------------------------------------------------------------------------------


def _same_url(a: str, b: str) -> bool:
    pa, pb = urlsplit(a), urlsplit(b)
    return (pa.scheme.lower(), pa.netloc.lower(), pa.path or "/", pa.query) == (
        pb.scheme.lower(),
        pb.netloc.lower(),
        pb.path or "/",
        pb.query,
    )


def check_page(facts: PageFacts) -> list[Finding]:
    """Page-level findings. Off-site canonicals and duplicates across pages are site checks (``crawl.py``)."""
    url = facts.url
    out: list[Finding] = []

    def add(rule: str, message: str, evidence: str = "", fix: str = "") -> None:
        out.append(make_finding(RULES, rule, message, url=url, evidence=evidence, fix=fix))

    if facts.status >= 400:
        add(
            "page.status",
            f"The page answers HTTP {facts.status}.",
            f"HTTP {facts.status}",
            "Fix or redirect the URL, and remove it from the sitemap and internal links.",
        )
        return out
    if not facts.is_html:
        add(
            "page.not-html",
            "The URL is not an HTML page, so page checks were skipped.",
            f"Content-Type: {facts.content_type or 'missing'}",
        )
        return out

    if not facts.title:
        add("page.title-missing", "The page has no <title>.", fix="Add a specific, descriptive <title>.")
    elif not TITLE_RANGE[0] <= len(facts.title) <= TITLE_RANGE[1]:
        add(
            "page.title-length",
            f"The title is {len(facts.title)} characters; about {TITLE_RANGE[0]}-{TITLE_RANGE[1]} is typical "
            "(practice).",
            facts.title,
            "Keep the title specific; long titles get cut in results.",
        )
    if not facts.meta_description:
        add(
            "page.description-missing",
            "The page has no meta description.",
            fix='Add <meta name="description"> summarising the page in one or two sentences.',
        )

    if not facts.canonicals:
        add(
            "page.canonical-missing",
            "The page has no canonical link.",
            fix='Add <link rel="canonical"> with the page\'s preferred URL.',
        )
    elif len(set(facts.canonicals)) > 1:
        add(
            "page.canonical-multiple",
            f"The page declares {len(facts.canonicals)} different canonical URLs; engines may ignore all.",
            ", ".join(facts.canonicals),
            "Keep exactly one canonical link.",
        )
    else:
        canonical = facts.canonicals[0]
        same_host = urlsplit(canonical).netloc.lower() == urlsplit(facts.final_url or url).netloc.lower()
        if same_host and not _same_url(canonical, facts.final_url or url):
            add(
                "page.canonical-elsewhere",
                "The canonical link points to a different URL on this site.",
                f"canonical {canonical}",
                "Confirm this page is a duplicate of the canonical one; otherwise point it at itself.",
            )

    noindex = [f'<meta name="{n}" content="{c}">' for n, c in facts.meta_robots if _has_noindex(c)]
    header = facts.headers.get("x-robots-tag", "")
    if _has_noindex(header):
        noindex.append(f"X-Robots-Tag: {header}")
    if noindex:
        add(
            "page.noindex",
            "The page asks search engines not to index it.",
            "; ".join(noindex),
            "Remove noindex if the page should appear in search and AI answers.",
        )

    if not facts.lang:
        add(
            "page.lang-missing",
            "The <html> element has no lang attribute.",
            fix='Add <html lang="en"> (or the page\'s language).',
        )

    h1s = facts.h1s
    if len(h1s) != 1:
        add(
            "page.h1-count",
            f"The page has {len(h1s)} H1 headings; one is clearest (practice).",
            " | ".join(h1s),
            "Use one H1 that states what the page is about.",
        )
    for (prev_level, prev_text), (level, text) in zip(facts.headings, facts.headings[1:], strict=False):
        if level > prev_level + 1:
            add(
                "page.heading-jump",
                f"Heading level jumps from H{prev_level} to H{level}.",
                f"h{prev_level} '{prev_text}' -> h{level} '{text}'",
                "Use heading levels in order so the outline makes sense.",
            )

    for error in facts.json_ld_errors:
        add(
            "page.jsonld-invalid",
            "A JSON-LD block is not valid JSON, so no reader can use it.",
            error,
            "Fix the JSON syntax; validate it before publishing.",
        )

    missing_og = [p for p in ("og:title", "og:image") if not facts.og.get(p)]
    if missing_og:
        add(
            "page.og-missing",
            f"Open Graph {' and '.join(missing_og)} missing; link previews fall back to guesses.",
            fix="Add og:title and og:image meta tags.",
        )

    if facts.images_without_alt:
        count = len(facts.images_without_alt)
        add(
            "page.img-alt-missing",
            f"{count} of {facts.images} image(s) have no alt attribute.",
            ", ".join(src for src in facts.images_without_alt[:5] if src),
            'Add alt text that describes each image (alt="" for decorative ones).',
        )

    if facts.is_article and not facts.dates:
        add(
            "page.dates-missing",
            "This looks like an article but shows no publication or update date.",
            fix="Show the date in <time datetime> and add datePublished/dateModified to the JSON-LD.",
        )

    _answer_checks(facts, add)

    if not facts.markdown_alternates:
        add(
            "page.markdown-alternate",
            'No Markdown version is linked (rel="alternate" type="text/markdown").',
            fix="Optional: publish the page as Markdown at the same URL + .md and link it.",
        )
    return out


def _has_noindex(content: str) -> bool:
    tokens = {t.strip().lower() for t in re.split(r"[,\s]+", content) if t.strip()}
    tokens |= {t.split(":", 1)[1] for t in tokens if ":" in t}
    return bool(tokens & {"noindex", "none"})


def _answer_checks(facts: PageFacts, add: Callable[..., None]) -> None:
    blocks = facts.blocks
    first_h1 = next((i for i, b in enumerate(blocks) if b[0] == "h" and b[1] == 1), None)
    if first_h1 is not None:
        paragraph: str | None = None
        for kind, level, text in blocks[first_h1 + 1 :]:
            if kind == "p":
                paragraph = text
                break
            if level == 2:
                break
        if paragraph is None:
            add(
                "page.answer-first",
                "No paragraph between the H1 and the next H2; the page does not answer first (practice).",
                f"H1 '{blocks[first_h1][2]}'",
                "Open with a short paragraph that answers the page's main question.",
            )
        elif word_count(paragraph) > ANSWER_FIRST_MAX_WORDS:
            add(
                "page.answer-first",
                f"The first paragraph after the H1 has {word_count(paragraph)} words; over "
                f"{ANSWER_FIRST_MAX_WORDS} buries the answer (practice).",
                paragraph[:160],
                "Lead with a direct answer of about 40-60 words, then the detail.",
            )
    low, high = QUESTION_ANSWER_RANGE
    for i, (kind, level, text) in enumerate(blocks):
        if kind != "h" or level not in (2, 3) or not text.rstrip().endswith("?"):
            continue
        following = blocks[i + 1] if i + 1 < len(blocks) else None
        words = word_count(following[2]) if following and following[0] == "p" else 0
        if not low <= words <= high:
            add(
                "page.question-answer-length",
                f"The answer under the question heading has {words} words; {low}-{high} works as a direct "
                "answer (practice: 40-60).",
                f"'{text}' -> {words} words",
                "Answer the question in the first paragraph under it, in about 40-60 words.",
            )
