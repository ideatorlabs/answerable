"""llms.txt: parse, validate, link-check and generate (https://llmstxt.org/, proposal of 2024-09-03, v2.1).

The file is Markdown in a fixed order: an H1 with the name (the only required part), a blockquote summary, an
optional standalone ``Base URL:`` line, free-text blocks (H3 and deeper allowed; H1 and H2 reserved), then H2
sections, each with an optional summary paragraph and a list of ``- [name](url): notes`` items.

llms.txt is a proposal, not a search ranking factor: Google says it is not needed for Google Search.
Answerable treats a missing file as information only.
"""

from __future__ import annotations

import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from urllib.parse import quote, urljoin, urlsplit

import httpx

from ._rules import CHECKED, RuleTable, make_finding
from .findings import Finding
from .http import Fetched, fetch

SPEC_URL = "https://llmstxt.org/"
GOOGLE_NOTE_URL = "https://developers.google.com/search/updates"

RULES: RuleTable = {
    "llmstxt.missing": ("info", SPEC_URL, CHECKED),
    "llmstxt.no-h1": ("error", SPEC_URL, CHECKED),
    "llmstxt.multiple-h1": ("warning", SPEC_URL, CHECKED),
    "llmstxt.no-summary": ("warning", SPEC_URL, CHECKED),
    "llmstxt.bad-link-line": ("warning", SPEC_URL, CHECKED),
    "llmstxt.h2-in-details": ("warning", SPEC_URL, CHECKED),
    "llmstxt.broken-link": ("warning", SPEC_URL, CHECKED),
    "llmstxt.relative-without-base": ("info", SPEC_URL, CHECKED),
    "llmstxt.optional-section": ("info", SPEC_URL, CHECKED),
}

_H1 = re.compile(r"^#[ \t]+(.+?)[ \t]*$")
_H2 = re.compile(r"^##[ \t]+(.+?)[ \t]*$")
_BASE_URL = re.compile(r"^Base URL:[ \t]*(\S+)[ \t]*$", re.IGNORECASE)
_ITEM = re.compile(r"^[-*+][ \t]+")
_LINK = re.compile(r"^[-*+][ \t]+\[([^\]]+)\]\(([^)\s]+)\)(?:[ \t]*:[ \t]*(.*?))?[ \t]*$")
_FENCE = re.compile(r"^(```|~~~)")

Page = tuple[str, str, str]  # (title, url, description)


@dataclass(frozen=True)
class LlmsLink:
    name: str
    url: str
    notes: str = ""
    line: int = 0


@dataclass
class LlmsSection:
    name: str
    summary: str = ""
    links: list[LlmsLink] = field(default_factory=list)
    line: int = 0


@dataclass(frozen=True)
class Issue:
    rule: str
    line: int
    text: str


@dataclass
class LlmsTxt:
    title: str | None = None
    summary: str = ""
    base_url: str = ""
    details: str = ""
    sections: list[LlmsSection] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)

    def links(self) -> list[LlmsLink]:
        return [link for section in self.sections for link in section.links]

    def section(self, name: str) -> LlmsSection | None:
        return next((s for s in self.sections if s.name == name), None)


def parse(text: str) -> LlmsTxt:
    """Parse llms.txt into its parts. Deviations from the format are kept in ``issues`` (never raised)."""
    doc = LlmsTxt()
    lines = text.lstrip("﻿").splitlines()
    n = len(lines)
    i = 0

    def skip_blank(j: int) -> int:
        while j < n and not lines[j].strip():
            j += 1
        return j

    i = skip_blank(i)
    first = _H1.match(lines[i]) if i < n else None
    if first:
        doc.title = first.group(1)
        i += 1
    else:
        doc.issues.append(Issue("llmstxt.no-h1", i + 1 if i < n else 1, lines[i] if i < n else ""))

    i = skip_blank(i)
    if i < n and lines[i].lstrip().startswith(">"):
        quoted = []
        while i < n and lines[i].lstrip().startswith(">"):
            quoted.append(lines[i].lstrip()[1:].strip())
            i += 1
        doc.summary = " ".join(q for q in quoted if q)
    else:
        doc.issues.append(Issue("llmstxt.no-summary", i + 1 if i < n else 1, lines[i] if i < n else ""))

    details: list[str] = []
    section: LlmsSection | None = None
    section_text: list[list[str]] = []  # paragraphs of free text in the current section, before its list
    in_fence = False
    in_list = False
    in_comment = False

    def close_section() -> None:
        if section is None:
            return
        paragraphs = [" ".join(p) for p in section_text if p]
        if paragraphs:
            section.summary = paragraphs[0]
        if len(paragraphs) > 1 or (paragraphs and not section.links):
            doc.issues.append(Issue("llmstxt.h2-in-details", section.line, f"## {section.name}"))

    for index in range(i, n):
        number = index + 1
        line = lines[index]
        stripped = line.strip()
        if _FENCE.match(stripped):
            in_fence = not in_fence
        if in_fence or (_FENCE.match(stripped) and section is None):
            if section is None:
                details.append(line)
            continue
        # HTML comments are valid Markdown and carry no content: skip them, single-line or multi-line.
        if in_comment or stripped.startswith("<!--"):
            in_comment = "-->" not in stripped[4 if not in_comment else 0 :]
            continue
        heading = _H2.match(line)
        if heading:
            close_section()
            section = LlmsSection(name=heading.group(1), line=number)
            doc.sections.append(section)
            section_text = [[]]
            in_list = False
            continue
        if _H1.match(line):
            doc.issues.append(Issue("llmstxt.multiple-h1", number, stripped))
            continue
        if section is None:
            base = _BASE_URL.match(stripped)
            if base and not doc.base_url and not (details and details[-1].strip()):
                doc.base_url = base.group(1)
                continue
            details.append(line)
            continue
        if not stripped:
            if not in_list:
                section_text.append([])
            continue
        if _ITEM.match(stripped):
            in_list = True
            link = _LINK.match(stripped)
            if link:
                section.links.append(
                    LlmsLink(link.group(1).strip(), link.group(2), link.group(3) or "", number)
                )
            else:
                doc.issues.append(Issue("llmstxt.bad-link-line", number, stripped))
            continue
        if in_list:
            if line[:1] in (" ", "\t") and section.links and section.links[-1].line == number - 1:
                last = section.links.pop()
                notes = f"{last.notes} {stripped}".strip()
                section.links.append(LlmsLink(last.name, last.url, notes, number))
            else:
                doc.issues.append(Issue("llmstxt.bad-link-line", number, stripped))
            continue
        section_text[-1].append(stripped)
    close_section()
    doc.details = "\n".join(details).strip()
    return doc


def _is_absolute(url: str) -> bool:
    return bool(urlsplit(url).scheme)


def validate(doc: LlmsTxt | str, *, url: str = "") -> list[Finding]:
    """Findings for one llms.txt (already fetched or read from disk)."""
    if isinstance(doc, str):
        doc = parse(doc)
    out: list[Finding] = []
    fixes = {
        "llmstxt.no-h1": "Start the file with '# Name of the site'.",
        "llmstxt.multiple-h1": "Keep one H1 at the top; use H3 for headings in free text.",
        "llmstxt.no-summary": "Add a one-paragraph '> summary' blockquote right after the H1.",
        "llmstxt.bad-link-line": "Write list items as '- [name](url): optional notes'.",
        "llmstxt.h2-in-details": "Keep H2 for file lists; use H3 for headings in free text.",
    }
    messages = {
        "llmstxt.no-h1": "llms.txt does not start with an H1 naming the site (the only required part).",
        "llmstxt.multiple-h1": "llms.txt has more than one H1; H1 is reserved for the name at the top.",
        "llmstxt.no-summary": "llms.txt has no blockquote summary after the H1.",
        "llmstxt.bad-link-line": "A list line is not a '- [name](url)' link.",
        "llmstxt.h2-in-details": "An H2 section holds free text instead of a file list.",
    }
    for issue in doc.issues:
        where = f"{url}:{issue.line}" if url else f"line {issue.line}"
        out.append(
            make_finding(
                RULES, issue.rule, messages[issue.rule], url=where, evidence=issue.text, fix=fixes[issue.rule]
            )
        )
    relative = [link for link in doc.links() if not _is_absolute(link.url)]
    if relative and not doc.base_url:
        out.append(
            make_finding(
                RULES,
                "llmstxt.relative-without-base",
                f"{len(relative)} link(s) are relative and there is no 'Base URL:' line; they resolve "
                "against the file's own URL.",
                url=url,
                evidence=", ".join(link.url for link in relative[:5]),
                fix="Use absolute URLs, or add a 'Base URL: https://example.com/' line after the summary.",
            )
        )
    for section in doc.sections:
        if section.name.strip().lower() == "optional":
            out.append(
                make_finding(
                    RULES,
                    "llmstxt.optional-section",
                    "An 'Optional' section is a community convention; the spec text does not define it.",
                    url=f"{url}:{section.line}" if url else f"line {section.line}",
                    evidence=f"## {section.name}",
                    fix="No change needed; readers may or may not skip it.",
                )
            )
    return out


def resolve(doc: LlmsTxt, link: LlmsLink, file_url: str = "") -> str:
    """The absolute URL a link points at, or '' when it is relative and nothing to resolve it against."""
    if _is_absolute(link.url):
        return link.url
    base = doc.base_url or file_url
    return urljoin(base, link.url) if _is_absolute(base) else ""


def check_links(
    doc: LlmsTxt,
    client: httpx.Client,
    *,
    url: str = "",
    limit: int = 100,
    delay: float = 0.0,
) -> tuple[list[Finding], list[str]]:
    """Fetch each link once; a non-2xx answer is ``llmstxt.broken-link``. Returns (findings, unverified)."""
    findings: list[Finding] = []
    unverified: list[str] = []
    seen: set[str] = set()
    targets: list[tuple[LlmsLink, str]] = []
    for link in doc.links():
        target = resolve(doc, link, url)
        if not target:
            unverified.append(f"llms.txt link '{link.url}' is relative and the file has no URL to resolve it")
            continue
        if target not in seen:
            seen.add(target)
            targets.append((link, target))
    if len(targets) > limit:
        unverified.append(f"llms.txt: {len(targets) - limit} more link(s) not checked (limit {limit})")
        targets = targets[:limit]
    for index, (link, target) in enumerate(targets):
        if index and delay:
            time.sleep(delay)
        got = fetch(client, target)
        if got.status == 0:
            unverified.append(f"llms.txt link {target}: {got.error}")
        elif not got.ok:
            findings.append(
                make_finding(
                    RULES,
                    "llmstxt.broken-link",
                    f"The llms.txt link '{link.name}' answers HTTP {got.status}.",
                    url=f"{url}:{link.line}" if url else target,
                    evidence=f"{target} -> HTTP {got.status}",
                    fix="Point the link at a page that answers 200, or remove it.",
                )
            )
    return findings, unverified


def check_fetched(
    fetched: Fetched,
    *,
    client: httpx.Client | None = None,
    check_links_too: bool = False,
    delay: float = 0.0,
) -> tuple[list[Finding], list[str], LlmsTxt | None]:
    """Findings for a fetched ``/llms.txt``. Returns (findings, unverified, parsed document or None)."""
    body = fetched.text.lstrip("﻿").lstrip()
    looks_html = body[:15].lower().startswith(("<!doctype", "<html")) or "html" in fetched.headers.get(
        "content-type", ""
    )
    if fetched.status == 0 or fetched.status >= 500:
        reason = fetched.error or f"HTTP {fetched.status}"
        return [], [f"llms.txt at {fetched.url}: could not fetch ({reason})"], None
    if not fetched.ok or looks_html:
        seen = f"HTTP {fetched.status}" + (", served an HTML page" if fetched.ok else "")
        missing = make_finding(
            RULES,
            "llmstxt.missing",
            "No llms.txt found. It is optional; Google says it is not needed for Google Search.",
            url=fetched.url,
            evidence=seen,
            fix="Optional: publish /llms.txt with an H1, a summary and lists of your key pages.",
        )
        return [missing], [], None
    doc = parse(fetched.text)
    findings = validate(doc, url=fetched.url)
    unverified: list[str] = []
    if check_links_too and client is not None:
        more, unverified = check_links(doc, client, url=fetched.url, delay=delay)
        findings += more
    return findings, unverified, doc


def _clean(text: str) -> str:
    return " ".join(text.split())


def _item(title: str, url: str, description: str) -> str:
    name = _clean(title).replace("[", "(").replace("]", ")") or url
    line = f"- [{name}]({quote(url.strip(), safe=':/?#[]@!$&*+,;=%~-._')})"
    description = _clean(description)
    return f"{line}: {description}" if description else line


def generate(
    site_name: str,
    summary: str,
    pages: Sequence[Page],
    sections: Mapping[str, Sequence[Page]] | None = None,
    *,
    details: str = "",
    base_url: str = "",
    pages_section: str = "Pages",
) -> str:
    """Write a valid llms.txt. ``pages`` go under ``pages_section``; ``sections`` add more H2 lists."""
    if not _clean(site_name):
        raise ValueError("llms.txt needs a site name for its H1")
    out = [f"# {_clean(site_name)}", ""]
    if _clean(summary):
        out += [f"> {_clean(summary)}", ""]
    if base_url:
        out += [f"Base URL: {base_url.strip()}", ""]
    if details.strip():
        out += [details.strip(), ""]
    groups: list[tuple[str, Sequence[Page]]] = []
    if pages:
        groups.append((pages_section, pages))
    groups += list((sections or {}).items())
    for name, items in groups:
        out += [f"## {_clean(name)}", ""]
        out += [_item(*page) for page in items]
        out.append("")
    return "\n".join(out).rstrip() + "\n"
